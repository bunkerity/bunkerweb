"""The New service wizard (/services/new): what its page is built from, and the sequence that creates the service.

THE SEQUENCING RULE lives in ``create_service_sequence`` and nowhere else. No single API call creates a service with its
attachments, so a creation is several calls, in this order:

1. ``create_service`` (always a draft; a draft takes no traffic), carrying the settings of an *Auto* certificate;
2. ``attach_upstream``;
3. ``attach_redirect``, one per redirect, in the order picked;
4. the certificate: ``attach_certificate`` (existing) or ``upload_certificate`` with the new service already in
   ``service_ids`` (custom: the upload creates the certificate and attaches it in the same call);
5. the template layers: one ``update_service`` writing ``USE_TEMPLATE``.

Before step 1 nothing exists, so everything refused there (a stale configuration, 409; a name that is taken or invalid; a bad
PEM, checked before the call) leaves **nothing created** and the page keeps the administrator's input.

From step 2 on the draft exists and is never rolled back: deleting it again would be one more write that can fail or race with
another administrator, and a draft takes no traffic. The first call that fails **stops the sequence**; the calls after it are
reported as ``skipped`` and the steps before it as ``done``, so the page can say exactly which part failed and which parts are
still to do, and link to the tab of the service page that finishes each of them. Nothing is retried: the service now exists, so
a second creation would be refused as a duplicate. Stopping (rather than carrying on with the independent steps) keeps the
report one sentence long and never leaves two half-made pieces.
"""

from io import BytesIO
from json import dumps
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from common_utils import split_templates  # type: ignore

from app.api_client import ApiClientError, ApiUnavailableError

# Step names, in the order the sequence runs them; the page words each one.
STEP_SERVICE = "service"
STEP_UPSTREAM = "upstream"
STEP_REDIRECT = "redirect"
STEP_CERTIFICATE = "certificate"
STEP_TEMPLATES = "templates"

DONE = "done"
FAILED = "failed"
SKIPPED = "skipped"

CERT_MODES = ("existing", "auto", "custom", "none")
AUTHORITIES = ("letsencrypt", "zerossl")

# Why nothing was created. The page words each one; ``message`` carries the API's own sentence when there is one.
REFUSAL_READONLY = "readonly"
REFUSAL_INVALID = "invalid"
REFUSAL_STALE = "stale"
REFUSAL_API = "api"
REFUSAL_UNAVAILABLE = "unavailable"

# The tab of the service page that finishes a step that did not happen.
FINISH_TAB = {STEP_UPSTREAM: "attachments", STEP_REDIRECT: "attachments", STEP_CERTIFICATE: "attachments", STEP_TEMPLATES: "template"}

MAX_NAMES = 20
MAX_REDIRECTS = 50
MAX_LAYERS = 20
MAX_PEM = 256 * 1024


def _message(error: Exception) -> str:
    return str(getattr(error, "message", "") or error)


def parse_request(data: Any) -> Tuple[Optional[Dict[str, Any]], str]:
    """The wizard's JSON as a clean request, or ``(None, why)``. Nothing is created from a request this refuses."""
    if not isinstance(data, dict):
        return None, "The request is not a JSON object."
    names = [name for name in str(data.get("server_name") or "").split() if name]
    if not names:
        return None, "The server name is missing."
    if len(names) > MAX_NAMES:
        return None, f"A service cannot answer to more than {MAX_NAMES} server names."

    def text(value: Any) -> str:
        return value.strip() if isinstance(value, str) else ""

    def id_list(value: Any, limit: int) -> Optional[List[str]]:
        if value in (None, ""):
            return []
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value) or len(value) > limit:
            return None
        return list(dict.fromkeys(item.strip() for item in value))

    redirects = id_list(data.get("redirects"), MAX_REDIRECTS)
    layers = id_list(data.get("templates"), MAX_LAYERS)
    if redirects is None or layers is None:
        return None, "The redirects or the templates are not a list of ids."

    cert_in = data.get("certificate") or {}
    if not isinstance(cert_in, dict):
        return None, "The certificate choice is malformed."
    mode = text(cert_in.get("mode")) or "none"
    if mode not in CERT_MODES:
        return None, "The certificate choice is not one of existing, auto, custom, none."
    certificate: Dict[str, Any] = {"mode": mode}
    if mode == "existing":
        certificate["id"] = text(cert_in.get("id"))
        if not certificate["id"]:
            return None, "Pick the certificate to attach."
    elif mode == "auto":
        authority = text(cert_in.get("ca")) or "letsencrypt"
        if authority not in AUTHORITIES:
            return None, "The certificate authority is not Let's Encrypt or ZeroSSL."
        certificate["ca"] = authority
        certificate["staging"] = bool(cert_in.get("staging")) and authority == "letsencrypt"
    elif mode == "custom":
        name = text(cert_in.get("name"))
        pem = cert_in.get("pem") if isinstance(cert_in.get("pem"), str) else ""
        key = cert_in.get("key") if isinstance(cert_in.get("key"), str) else ""
        if not name or len(name) > 256:
            return None, "Name the certificate (256 characters at most)."
        if not pem.strip() or not key.strip():
            return None, "A PEM certificate and its private key are both required."
        if len(pem) > MAX_PEM or len(key) > MAX_PEM:
            return None, "The certificate or the key is too large."
        certificate.update({"name": name, "pem": pem, "key": key})

    return {
        "names": names,
        "upstream": text(data.get("upstream")),
        "redirects": redirects,
        "templates": layers,
        "certificate": certificate,
    }, ""


def auto_certificate_variables(certificate: Dict[str, Any]) -> Dict[str, str]:
    """The service settings an *Auto* certificate is: the letsencrypt plugin's own, nothing new. Requested when the service is online."""
    if certificate.get("mode") != "auto":
        return {}
    variables = {"AUTO_LETS_ENCRYPT": "yes", "LETS_ENCRYPT_SERVER": certificate["ca"]}
    if certificate.get("staging"):
        variables["USE_LETS_ENCRYPT_STAGING"] = "yes"
    return variables


def _failed(step: str, error: Exception, target: str = "") -> Dict[str, Any]:
    return {
        "step": step,
        "target": target,
        "state": FAILED,
        "status": getattr(error, "status_code", None),
        "message": _message(error),
        "unavailable": isinstance(error, ApiUnavailableError),
    }


def create_service_sequence(api: Any, request: Dict[str, Any], *, pem_refusal: Optional[Callable[[bytes, bytes], str]] = None) -> Dict[str, Any]:
    """Run the creation (see the module docstring). ``request`` comes from ``parse_request``.

    Returns ``{"outcome": "none"|"complete"|"partial", "service": id, "steps": [...], ...}``:

    - ``none``: nothing was created; ``refusal`` is one of the ``REFUSAL_*`` codes and ``message`` the reason.
    - ``complete``: the draft exists and every step is ``done``.
    - ``partial``: the draft exists; ``steps`` says which step failed (``state == "failed"``, with the API's ``message``), which
      were ``done`` and which ``skipped``, and ``todo`` lists the ``(step, target)`` pairs still to do.
    """
    names: List[str] = request["names"]
    service = names[0]
    certificate = request["certificate"]

    if certificate["mode"] == "custom" and pem_refusal is not None:
        # Before the first write: a PEM the API would refuse at step 4 must not leave a half-made service behind.
        reason = pem_refusal(certificate["pem"].encode("utf-8"), certificate["key"].encode("utf-8"))
        if reason:
            return {"outcome": "none", "refusal": REFUSAL_INVALID, "message": reason, "service": "", "steps": []}

    variables = {"SERVER_NAME": " ".join(names)} | auto_certificate_variables(certificate)
    try:
        api.create_service(" ".join(names), variables=variables, is_draft=True)
    except ApiClientError as error:
        # 409 is the stale-configuration answer: another save landed between the page and this one.
        refusal = REFUSAL_STALE if error.status_code == 409 else REFUSAL_API
        return {"outcome": "none", "refusal": refusal, "status": error.status_code, "message": _message(error), "service": "", "steps": []}
    except ApiUnavailableError as error:
        return {"outcome": "none", "refusal": REFUSAL_UNAVAILABLE, "message": _message(error), "service": "", "steps": []}

    steps: List[Dict[str, Any]] = [{"step": STEP_SERVICE, "target": service, "state": DONE}]

    def attach_certificate() -> None:
        if certificate["mode"] == "existing":
            api.attach_certificate(certificate["id"], service, primary=True)
        elif certificate["mode"] == "custom":
            api.upload_certificate(
                ("certificate.pem", BytesIO(certificate["pem"].encode("utf-8")), "application/x-pem-file"),
                ("private-key.pem", BytesIO(certificate["key"].encode("utf-8")), "application/x-pem-file"),
                name=certificate["name"],
                description="",
                service_ids=dumps([service]),
                primary="true",
                renewal_metadata="{}",
            )

    plan: List[Tuple[str, str, Callable[[], Any]]] = []
    if request["upstream"]:
        plan.append((STEP_UPSTREAM, request["upstream"], lambda: api.attach_upstream(request["upstream"], service)))
    for redirect_id in request["redirects"]:
        plan.append((STEP_REDIRECT, redirect_id, lambda redirect_id=redirect_id: api.attach_redirect(redirect_id, service)))
    if certificate["mode"] in ("existing", "custom"):
        plan.append((STEP_CERTIFICATE, certificate.get("id") or certificate.get("name", ""), attach_certificate))
    if request["templates"]:
        plan.append(
            (STEP_TEMPLATES, " ".join(request["templates"]), lambda: api.update_service(service, variables={"USE_TEMPLATE": " ".join(request["templates"])}))
        )

    broken = False
    for step, target, call in plan:
        if broken:
            steps.append({"step": step, "target": target, "state": SKIPPED})
            continue
        try:
            call()
        except (ApiClientError, ApiUnavailableError) as error:
            steps.append(_failed(step, error, target))
            broken = True
        else:
            steps.append({"step": step, "target": target, "state": DONE})

    todo = [(entry["step"], entry["target"]) for entry in steps if entry["state"] != DONE]
    return {"outcome": "partial" if todo else "complete", "service": service, "steps": steps, "todo": todo}


def finish_tab(todo: Iterable[Tuple[str, str]]) -> str:
    """The tab of the service page where the first undone step is finished."""
    for step, _ in todo:
        if step in FINISH_TAB:
            return FINISH_TAB[step]
    return ""


def layers_in_catalog(value: Any, templates: Dict[str, Any]) -> List[str]:
    """The layers of a ``template=`` / ``templates=`` query argument that the catalog knows, in order, once each."""
    return [template_id for template_id in dict.fromkeys(split_templates(value)) if template_id in templates and template_id != "ui"]


def _rows(payload: Any, key: str) -> List[Dict[str, Any]]:
    rows = payload.get(key, []) if isinstance(payload, dict) else []
    return [row for row in rows if isinstance(row, dict) and row.get("id")]


def wizard_data(
    *,
    templates: Dict[str, Dict[str, Any]],
    upstreams: Any,
    redirects: Any,
    certificates: Any,
    taken: Iterable[str],
    start_layers: List[str],
    name_of: Callable[[str, Dict[str, Any]], str],
    desc_of: Callable[[str, Dict[str, Any]], str],
    unavailable: Iterable[str] = (),
) -> Dict[str, Any]:
    """What the page hands its script: the choices, as plain data (the script writes them with ``textContent`` only).

    ``upstreams`` / ``redirects`` / ``certificates`` are the API's list answers (``{"upstreams": [...]}`` ...); a list the API
    could not give arrives as ``None`` and its name in ``unavailable``, so the page says so instead of showing an empty choice.
    """
    return {
        "taken": sorted({name.lower() for name in taken}),
        "start": start_layers,
        "unavailable": sorted(unavailable),
        "templates": [
            {
                "id": template_id,
                "name": name_of(template_id, data),
                "desc": desc_of(template_id, data),
                "settings": len(data.get("settings") or {}),
                "steps": len(data.get("steps") or []),
            }
            for template_id, data in templates.items()
            if template_id != "ui"
        ],
        "upstreams": [
            {
                "id": row["id"],
                "name": row.get("name") or row["id"],
                "protocol": row.get("protocol") or "http",
                "ssl": bool(row.get("backend_ssl")),
                "servers": [str(server.get("host", "")) for server in row.get("servers") or [] if isinstance(server, dict)],
                "services": len(row.get("services") or []),
            }
            for row in _rows(upstreams, "upstreams")
        ],
        "redirects": [
            {
                "id": row["id"],
                "name": row.get("name") or row["id"],
                "code": row.get("status_code"),
                "from": row.get("from_path") or "",
                "to": row.get("to_url") or "",
                "services": len(row.get("services") or []),
            }
            for row in _rows(redirects, "redirects")
        ],
        "certificates": [
            {
                "id": row["id"],
                "name": row.get("name") or row["id"],
                "source": row.get("source") or "",
                "issuer": row.get("issuer") or "",
                "sans": [str(san) for san in row.get("sans") or []] or ([str(row["common_name"])] if row.get("common_name") else []),
                "status": row.get("status") or "valid",
                "valid_to": str(row.get("valid_to") or "")[:10],
                "services": len(row.get("attachments") or []),
            }
            for row in _rows(certificates, "certificates")
        ],
    }
