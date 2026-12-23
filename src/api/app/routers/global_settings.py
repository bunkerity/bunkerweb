from typing import Any, Dict, List, Mapping, Optional, Tuple

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from antibot_settings import antibot_refusals_for, drops_antibot_settings, own_stored_config, touches_antibot  # type: ignore
from db_methods.common import SAVE_REFUSAL_PREFIX, STALE_CONFIG_ERROR  # type: ignore
from ports import HTTP_PORT_SETTING  # type: ignore
from service_prefix import new_service_prefix_conflicts  # type: ignore

from ..auth.guard import guard
from ..http01 import http01_refusals_for, with_surviving_rows
from ..utils import (
    LOGGER,
    SECRET_PLACEHOLDER,
    api_port_refusal,
    caller_may_write,
    get_db,
    is_unchanged,
    masked_setting_keys,
    redact_secret_settings,
    reportable_config,
    secret_setting_ids,
)
from ..schemas import GlobalSettingsUpdate, ValidateSettingRequest, SaveConfigRequest
from .lock_refusal import LOCK_REFUSAL_STATUS, is_lock_refusal

config_router = APIRouter(prefix="/global_config", tags=["global_settings"])

# The settings whose value decides whether a service can still answer an ACME http-01 challenge.
# ``HTTP_PORT`` counts in both directions: moving the FLEET's list makes a service that spelled out
# the old one look moved, exactly as moving the service's own list does.
HTTP01_SETTINGS = ("AUTO_LETS_ENCRYPT", "LETS_ENCRYPT_CHALLENGE", "LETS_ENCRYPT_PASSTHROUGH", HTTP_PORT_SETTING)
_HTTP01_SUFFIXES = tuple(f"_{name}" for name in HTTP01_SETTINGS)


def _touches_http01(keys) -> bool:
    """Whether a payload can change the answer to "can this service still be validated?".

    Matched on the SUFFIX, so a service-prefixed key counts too. That is not defensive breadth: an
    autoconf payload carries every label as ``<server_name>_AUTO_LETS_ENCRYPT`` and can contain no
    global row at all (``autoconf/Config.py:__get_full_env`` builds ``SERVER_NAME``, ``MULTISITE``
    and prefixed keys), so a global-only test would skip exactly the path this gate exists for.

    A trailing ``_<digits>`` is dropped first, because a port list is spelled ``HTTP_PORT_1``.
    Over-matching costs nothing -- this only decides whether the real check below runs at all.
    """
    for key in keys:
        head, _, tail = key.rpartition("_")
        if head and tail.isdigit():
            key = head
        if key in HTTP01_SETTINGS or key.endswith(_HTTP01_SUFFIXES):
            return True
    return False


def _http01_refusal_message(db, config: Mapping[str, Any], server_names) -> Optional[str]:
    """The 400 body for a fleet-wide write that would strand one or more services, or None.

    Every offending service is named with its own reason: unlike a single-service write, one
    global change can reach many at once, and an operator who is told about the first of five
    fixes it and gets refused again four times.
    """
    refusals = http01_refusals_for(db, config, server_names)
    if not refusals:
        return None
    return " ".join(refusals[name] for name in sorted(refusals))


router = APIRouter(prefix="/global_settings", tags=["global_settings"])


def _is_shared_bearer(request: Request) -> bool:
    """Whether the guard authenticated this request with the shared admin bearer (``API_TOKEN``).

    The test is the credential type ``guard`` records (``auth_credential``: ``bearer``, ``basic`` or
    ``biscuit``), never the subject: Basic auth copies the caller's username into ``auth_subject``, so a
    Basic admin named ``api-token`` would carry the bearer's own label. A Biscuit is never ``bearer``.
    """
    state = request.state
    return getattr(state, "auth_admin", False) is True and getattr(state, "auth_credential", None) == "bearer"


def _is_template_key(key: str) -> bool:
    return key == "USE_TEMPLATE" or key.endswith("_USE_TEMPLATE")


def _unknown_template_error(db, key: str, value: str) -> Optional[str]:
    """ "KEY: unknown template ..." when ``value`` names a template that does not exist, else None.

    USE_TEMPLATE's regex cannot express "these ids exist", so an unknown layer is caught referentially
    or not at all. Same wording as ``routers/services.py:_invalid_variables``.
    """
    unknown = db.unknown_template_layers(value)
    if not unknown:
        return None
    return f"{key}: " + ", ".join(f'unknown template "{layer}" at position {position}' for position, layer in unknown)


@config_router.get("", dependencies=[Depends(guard)])
@router.get("", dependencies=[Depends(guard)])
def read_global_settings(
    request: Request,
    full: bool = False,
    methods: bool = False,
    with_drafts: bool = False,
    filtered_settings: Optional[List[str]] = Query(None),
    global_only: bool = True,
    with_setting_drafts: bool = False,
) -> JSONResponse:
    """Read the current global settings.

    Secret settings are masked unless the caller may also update the global config.

    Args:
        full: Include all settings, even those with default values
        methods: Include method metadata for each setting
        with_drafts: Include draft services when computing settings
        filtered_settings: Only return these setting IDs
        global_only: If False, include per-service settings
        with_setting_drafts: Return RAW-editor setting drafts with their stored value (and
            `is_draft: true` when `methods`) instead of the effective value they leave in place
    """
    db = get_db()
    fs = tuple(filtered_settings) if filtered_settings else None
    if full:
        conf = db.get_config(
            global_only=global_only,
            methods=methods,
            with_drafts=with_drafts,
            filtered_settings=fs,
            with_setting_drafts=with_setting_drafts,
        )
    else:
        # `get_config(methods=True)` then reduce, NOT `get_non_default_settings`: the latter reports
        # stored rows only, so a value a TEMPLATE supplies never appeared even though the generator
        # renders it. See `reportable_config`.
        resolved = db.get_config(
            global_only=global_only,
            methods=True,
            with_drafts=with_drafts,
            filtered_settings=fs,
            with_setting_drafts=with_setting_drafts,
        )
        conf = reportable_config(resolved, methods=methods)
        # A service's name comes from its row even without a SERVER_NAME override. The UI
        # round-trips this snapshot; dropping that identity files its settings under another service.
        for service in str(resolved.get("SERVER_NAME", {}).get("value", "")).split():
            key = f"{service}_SERVER_NAME"
            if key in resolved:
                conf[key] = resolved[key] if methods else resolved[key]["value"]
    if not caller_may_write(request, "global_config", "global_config_update"):
        conf = redact_secret_settings(conf, secret_setting_ids(db))
    return JSONResponse(status_code=200, content={"status": "success", "settings": conf})


def _masked_value_refusal(settings: Mapping[str, Any]) -> Optional[JSONResponse]:
    """The 400 for a write that sends back the mask a read returned for a secret: storing it would replace the credential by its mask."""
    masked = masked_setting_keys({key: "" if value is None else str(value) for key, value in settings.items()}, get_db())
    if not masked:
        return None
    message = f"The value {SECRET_PLACEHOLDER} is the placeholder for a hidden secret or credential, not a value: {', '.join(masked)}"
    return JSONResponse(status_code=400, content={"status": "error", "message": message})


def _current_api_global_overrides() -> Tuple[Dict[str, str], Dict[str, Dict[str, str]]]:
    """Return current global settings owned by method 'api', plus every row's owner and value.

    Two results out of a single query, because a PATCH needs both: the 'api' subset is the base
    it merges into, and each row's (method, value) decides whether a key it carries is actually
    writable.

    Despite its name, ``get_non_default_settings`` joins Settings with Global_values, so it
    yields one entry per EXISTING global row -- not a value != default filter. Those are the rows
    ``save_config`` UPDATEs rather than INSERTs, which is what the ownership rule applies to. It
    is not a perfect mirror of save_config's key resolution: a row is keyed with its numeric
    suffix only when the setting is `multiple` AND the suffix is > 0, so a suffix-0 row comes back
    keyed plainly. Callers must normalise before looking a payload key up.

    Returns ({setting_id: value} for api-owned rows, {setting_id: {"method", "value"}} for all).
    """
    overrides: Dict[str, str] = {}
    rows: Dict[str, Dict[str, str]] = {}
    conf = get_db().get_non_default_settings(global_only=True, methods=True, with_drafts=False)
    for key, meta in conf.items():
        try:
            if not isinstance(meta, dict):
                continue
            method = meta.get("method")
            value = str(meta.get("value", ""))
            if method:
                rows[key] = {"method": str(method), "value": value}
            if method == "api":
                overrides[key] = value
        except Exception:
            # Be robust to unexpected values
            continue
    return overrides, rows


@router.post("/validate", dependencies=[Depends(guard)])
def validate_setting(req: ValidateSettingRequest) -> JSONResponse:
    """Validate a setting name and optionally its value."""
    db = get_db()
    success, err = db.is_valid_setting(
        req.setting,
        value=req.value,
        multisite=req.multisite,
        extra_services=req.extra_services,
    )
    return JSONResponse(
        status_code=200,
        content={"status": "success", "valid": success, "error": err},
    )


@router.get("/config_token", dependencies=[Depends(guard)])
def read_config_token(request: Request) -> JSONResponse:
    """The version of the stored ui/api configuration, to send back as ``config_token`` on ``PUT /global_settings/config``.

    Read it BEFORE the configuration the save is built from: the save is then answered 409, nothing written, when another
    change landed in between. For a caller that may write the global configuration only: it is a digest of every value a
    save of this kind can rewrite.
    """
    if not caller_may_write(request, "global_config", "global_config_update"):
        return JSONResponse(status_code=403, content={"status": "error", "message": "Writing the global configuration is required to read its version"})
    return JSONResponse(status_code=200, content={"status": "success", "token": get_db().get_config_token()})


@router.put("/config", dependencies=[Depends(guard)])
def save_config(req: SaveConfigRequest, request: Request) -> JSONResponse:
    """Save a complete config environment dict.

    Used by Autoconf to persist its merged configuration.
    Returns the list of changed plugin IDs on success.

    A configuration that would strand a service's http-01 challenge is refused with a 400 for an
    interactive caller and logged-then-saved for ``method="autoconf"`` -- see the branch below.
    That exception is granted to the shared admin bearer (what autoconf authenticates with) only:
    ``method`` is a body field, so a Basic admin or a delegated Biscuit naming ``autoconf`` is
    checked like every other caller.
    """
    db = get_db()
    autoconf_exemption = req.method == "autoconf" and _is_shared_bearer(request)
    # Autoconf reads the environment, never this API, so it cannot be echoing a mask back.
    if not autoconf_exemption and (refusal := _masked_value_refusal(req.config)):
        return refusal

    # Semantic gate, deliberately beyond this endpoint's payload-shape contract. The payload is
    # the desired state here (`Database.save_config` deletes any in-scope key it omits), except
    # for the rows another component owns, which stay: judge it with them.
    #
    # This is the autoconf settings-apply path -- `src/autoconf/Config.py:apply()` reaches it
    # through `AutoconfApiClient.save_config` -- and the UI's config editor
    # (`ui/app/models/config.py`) reaches it too. Both used to persist a service that had been
    # moved off the fleet's HTTP listener while asking for an http-01 challenge, and the failure
    # surfaced sixty seconds later inside the certificate job.
    server_names = str(req.config.get("SERVER_NAME", "") or "").split()
    if server_names and _touches_http01(req.config):
        refusal = _http01_refusal_message(db, with_surviving_rows(db, req.config, HTTP01_SETTINGS, req.method, server_names), server_names)
        if refusal:
            # Split by CALLER, and only here. `autoconf` is a declarative reconciler with no
            # operator in the loop, and its payload is the WHOLE fleet: refusing it would leave
            # every other service unconfigured too -- on a first boot, nothing at all -- because
            # one container carries a bad label. That trades one service's certificate failure for
            # a fleet-wide outage, which is strictly worse than the defect being fixed. So the same
            # message is logged and the configuration is saved UNCHANGED: the offending service's
            # http-01 order then fails exactly as it does today, no worse, but the diagnostic
            # arrives at apply time instead of sixty seconds later inside a job.
            #
            # Nothing is rewritten to make it valid. Silently moving a port or switching a
            # challenge would be a reconciler deciding what the operator meant.
            #
            # The exemption is for the shared admin bearer, the credential autoconf actually uses. A
            # delegated credential (a Biscuit token scoped to global configuration) is narrower than
            # that token by design and must not inherit an admin-only compatibility exception just by
            # writing `"method": "autoconf"` in its body.
            #
            # Every other method reaching here is a human editing one thing -- the UI config editor
            # (`ui`), `manual`, `wizard` -- where the 400 is the whole point: they see it and fix
            # their input. `scheduler` is allowed by the schema but never arrives: the scheduler
            # shells out to `gen/save_config.py` (main.py:196, :645, :726) and has no client method
            # for this endpoint. If that is ever wired up, it belongs on the autoconf side of this
            # branch for exactly the same reason.
            if autoconf_exemption:
                LOGGER.error(f"Saving an autoconf configuration that strands an http-01 challenge: {refusal}")
            else:
                return JSONResponse(status_code=400, content={"status": "error", "message": refusal})

    # A service id that is a `<id>_` prefix of another would read that service's settings (`app` / `app_api`), and
    # `Database.save_config` would store them without a word. The UI rename reaches here as the old id gone and the new
    # one added. Judged for the ids this save adds only, so a pair that already clashes keeps saving. Same split by
    # CALLER as the gates around it: autoconf's payload is the whole fleet, so one bad label is logged, not allowed to
    # refuse every other service.
    stored_config = db.get_non_default_settings(methods=False, with_drafts=True) if server_names else {}
    if server_names:
        stored_roster = str(stored_config.get("SERVER_NAME", "") or "").split()
        if clashes := new_service_prefix_conflicts(stored_roster, server_names):
            # Two new ids that clash with each other are one pair, not two.
            pairs = {frozenset(pair): pair for pair in sorted(clashes.items(), reverse=True)}
            message = " ".join(f"Service IDs {name} and {other} share a settings prefix" for name, other in sorted(pairs.values()))
            if autoconf_exemption:
                LOGGER.error(f"Saving an autoconf configuration with service IDs that share a settings prefix: {message}")
            else:
                return JSONResponse(status_code=400, content={"status": "error", "message": message})

    # A challenge provider selected without the settings it needs saves fine and then answers 403 to every
    # visitor (antibot.lua denies it). Same split by CALLER as above, for the same reason: autoconf's payload
    # is the whole fleet, so one bad label is logged, not allowed to refuse every other service. Judged
    # against the stored configuration, so a service whose antibot settings this save leaves alone keeps saving.
    if server_names and (touches_antibot(req.config) or drops_antibot_settings(req.config, stored_config)):
        refusals = antibot_refusals_for(db, req.config, server_names, stored_config, req.draft_settings, save_method=req.method)
        if refusals:
            message = " ".join(refusals[name] for name in sorted(refusals))
            if autoconf_exemption:
                LOGGER.error(f"Saving an autoconf configuration with an incomplete antibot provider: {message}")
            else:
                return JSONResponse(status_code=400, content={"status": "error", "message": message})

    # Refuse an unknown template by ROUTE, not by the method the body names: `method` is a field the
    # caller controls, and `Database.save_config` only refuses for "ui"/"api", so naming "manual" or
    # "wizard" stored a template that does not exist. The one exemption is autoconf, which reads the
    # environment, where a template an external plugin ships is named before the plugin is installed
    # (refusing would fail the first-boot save). It is granted to the shared admin bearer only: see
    # `_is_shared_bearer`.
    #
    # Only the values this save CHANGES, like the check in `config_save.py`: the payload is the whole
    # desired state, and a stored unknown template (from the environment) must not refuse an
    # unrelated save that round-trips it.
    if not autoconf_exemption and any(_is_template_key(key) for key in req.config):
        stored = db.get_non_default_settings(methods=False, with_drafts=True)
        invalid = []
        for key, value in req.config.items():
            if not _is_template_key(key):
                continue
            previous = stored.get(key)
            if previous is not None and value == str(previous):
                continue
            if error := _unknown_template_error(db, key, value):
                invalid.append(error)
        if invalid:
            return JSONResponse(status_code=400, content={"status": "error", "message": "Invalid settings: " + "; ".join(invalid)})

    # The check above reads outside the write transaction, so a template deleted after it would still
    # be stored. Wherever the route checks, ask the save to repeat the check under its lock.
    # `refuse_unknown_templates` is a `Database.save_config` keyword (lane FIX-LOCK-3): left unset it
    # keeps the old rule (refuse for ui/api), which is what the autoconf exemption needs.
    extra = {} if autoconf_exemption else {"refuse_unknown_templates": True}
    if req.config_token is not None:
        extra["config_token"] = req.config_token
    ret = db.save_config(req.config, req.method, changed=req.changed, disable_cleanup=req.disable_cleanup, draft_settings=req.draft_settings, **extra)
    if isinstance(ret, str):
        # The database's own refusal of an unknown template (raised under the lock) is the same 400 as the pre-save check.
        code = (
            LOCK_REFUSAL_STATUS
            if is_lock_refusal(ret) or ret == STALE_CONFIG_ERROR or ret.startswith(SAVE_REFUSAL_PREFIX)
            # The request's own fault: an invalid value, a path or a server type an attached resource rules out ("Redirect …",
            # "Upstream …" and "Service …" are how the location conflicts start), a resource group.
            else (
                400
                if ret.startswith(("Invalid setting", "Cannot ", "Redirect ", "Upstream ", "Service "))
                or any(hint in ret.lower() for hint in ("read-only", "resource group", "unknown template"))
                else 500
            )
        )
        return JSONResponse(status_code=code, content={"status": "error", "message": ret})
    # ret is a set of changed plugin IDs
    return JSONResponse(
        status_code=200,
        content={"status": "success", "changed_plugins": sorted(ret)},
    )


@config_router.patch("", dependencies=[Depends(guard)])
@router.patch("", dependencies=[Depends(guard)])
def update_global_settings(payload: GlobalSettingsUpdate) -> JSONResponse:
    """Update global settings.

    Args:
        payload: JSON object with setting key-value pairs to update
    """
    # Normalize values to strings (DB expects strings for settings)
    to_set: Dict[str, str] = {}
    for k, v in payload.root.items():
        to_set[str(k)] = "" if v is None else str(v)

    # What a read-only client saw must never be stored back as a credential.
    if refusal := _masked_value_refusal(to_set):
        return refusal

    db = get_db()

    # Validate only the keys in THIS payload, never the merged base dict: a pre-existing
    # invalid row written before this check existed must not block an unrelated future save.
    invalid = []
    # Only what changes is judged, as in the UI: a stored value that fails today's rule and is sent back as read is not refused.
    current = db.get_config(global_only=True, methods=False)
    for key, value in to_set.items():
        if is_unchanged(current, key, value):
            continue
        ok, err = db.is_valid_setting(key, value=value)
        if not ok:
            invalid.append(f"{key}: {err}")
            continue
        # The regex of the API ports lets `70000` through, and an instance row holding it makes `API.from_instance` raise.
        if reason := api_port_refusal(key, value):
            invalid.append(f"{key}: {reason}")
            continue
        # See routers/services.py:_invalid_variables -- USE_TEMPLATE's regex cannot express
        # "these ids exist", so an unknown layer is caught referentially or not at all.
        if key == "USE_TEMPLATE" and (error := _unknown_template_error(db, key, value)):
            invalid.append(error)
    if invalid:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "Invalid settings: " + "; ".join(invalid)},
        )

    _, rows = _current_api_global_overrides()

    # save_config only overwrites a row whose method 'api' is allowed to take over
    # (Database._methods_are_compatible). Every other owner -- scheduler (env-var origin, the
    # dominant case in Docker/compose), autoconf, manual, wizard -- is skipped with no error and
    # no changed plugin, which is how this endpoint used to answer 200 "success" having written
    # nothing. Reject the whole payload instead: all-or-nothing matches the validation block
    # above, and a silently half-applied write is exactly the defect being fixed here.
    #
    # SCOPE, deliberately narrow -- this reports a refusal, it does not reproduce save_config's
    # resolution, and it cannot without duplicating the whole thing:
    #   * plain and `_<n>`-suffixed GLOBAL keys only. A service-prefixed key (`www.x.com_FOO`)
    #     has no entry here and still passes through to be dropped silently.
    #   * SERVER_NAME is exempt. get_non_default_settings unconditionally replaces its entry with
    #     the service list under a synthetic method="scheduler" (db_methods/config_read.py), so
    #     the owner it reports is not the row's real owner and would raise a bogus 409.
    #   * the value comparison is raw, while save_config compares against
    #     `_canonicalize_stored_value` of the incoming value, so a non-canonical spelling of the
    #     value already stored ("true" for "yes", " info ") can still 409. Erring towards a
    #     spurious conflict is the safe direction; erring towards a false success is the bug.
    #   * it assumes `file_name_changed` is always False, which holds only because no caller
    #     passes `file_names` to save_config. Wiring that up means revisiting this gate: that one
    #     branch writes even when the methods are incompatible.
    conflicts = []
    for key, value in to_set.items():
        if key == "SERVER_NAME":
            continue
        # A suffix-0 row is keyed plainly, so `FOO_0` must be looked up as `FOO` -- save_config
        # resolves both to (setting=FOO, suffix=0). Without this, `FOO_0` skipped the gate and
        # got the silent 200 this endpoint is being fixed for. `FOO_10` is unaffected.
        row = rows.get(key) or (rows.get(key[:-2]) if key.endswith("_0") else None)
        # No row means save_config INSERTs it whatever the method: nothing to conflict with.
        if not row:
            continue
        # An exact re-write of the stored value changes nothing, so save_config would not have
        # written it either and nothing is being dropped -- the old 200 was truthful there. Only
        # a value that would actually change is a refused write. This matters: the canonical way
        # to drive a merge-PATCH is GET the config, edit one key, PATCH the whole dict back, and
        # in Docker nearly every non-default global is scheduler-owned.
        if row["value"] == value:
            continue
        if not db._methods_are_compatible("api", row["method"]):
            conflicts.append(f"{key} ({row['method']})")
    if conflicts:
        return JSONResponse(
            status_code=409,
            content={"status": "error", "message": "Settings managed elsewhere: " + "; ".join(conflicts)},
        )

    # Semantic gate, and the ONE check here that is not payload-only. Everything above judges the
    # incoming keys alone, on purpose (see both comments), because a pre-existing invalid or
    # foreign-owned row must not block an unrelated save. This one cannot be payload-only:
    # "can this service still answer an http-01 challenge?" is a property of the MERGED config --
    # the challenge is global while the port that breaks it is per-service -- and a fleet-wide
    # write reaches every service at once. It keeps the spirit of the rule by firing only when the
    # payload actually carries a setting that decides the answer: a PATCH touching none of them
    # cannot strand anything and pays no snapshot read.
    if _touches_http01(to_set):
        snapshot = db.get_non_default_settings(methods=False, with_drafts=True)
        # The roster is taken BEFORE the overlay and from the database, not from the payload: this
        # save passes skip_service_management=True, so a SERVER_NAME in the payload creates and
        # deletes nothing, and the services that can be stranded are the ones that already exist.
        server_names = str(snapshot.get("SERVER_NAME", "") or "").split()
        snapshot.update(to_set)
        refusal = _http01_refusal_message(db, snapshot, server_names) if server_names else None
        if refusal:
            return JSONResponse(status_code=400, content={"status": "error", "message": refusal})

    # Same gate as the full save above, on the merged result: the provider and its keys can arrive in
    # different requests, and a global key can complete or break every service that inherits it.
    if touches_antibot(to_set):
        snapshot = db.get_non_default_settings(methods=False, with_drafts=True)
        # Without the inherited copies the snapshot makes under each service: they would keep a global value this save blanks.
        merged = own_stored_config(db)
        merged.update(to_set)
        refusals = antibot_refusals_for(db, merged, str(snapshot.get("SERVER_NAME", "") or "").split(), snapshot)
        if refusals:
            return JSONResponse(status_code=400, content={"status": "error", "message": " ".join(refusals[name] for name in sorted(refusals))})

    # `partial`: only the keys of this payload are written. The base used to be the rows the API owns, so
    # `save_config` read every global row the Web UI or the setup wizard had saved as removed and deleted it.
    ret = db.save_config(to_set, "api", changed=True, skip_service_management=True, partial=True)
    if isinstance(ret, str):
        code = (
            LOCK_REFUSAL_STATUS
            if is_lock_refusal(ret)
            else (
                400
                if ret
                and any(
                    hint in ret.lower()
                    for hint in (
                        "read-only",
                        "already exists",
                        "doesn't exist",
                        "resource group",
                    )
                )
                else (200 if ret == "" else 500)
            )
        )
        status = "success" if code == 200 else "error"
        return JSONResponse(
            status_code=code,
            content={"status": status, "message": ret} if status == "error" else {"status": status},
        )
    # Success: return list of plugins impacted (may be empty set)
    return JSONResponse(status_code=200, content={"status": "success"})
