from datetime import datetime
from re import sub
from typing import Annotated, Any, List, Optional, Union

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, field_validator

from ip_identity import normalize_ip  # type: ignore

from ..auth.guard import guard
from ..utils import USER_PASSWORD_RX, gen_password_hash, get_db, is_bcrypt_hash, password_exceeds_bcrypt_limit

router = APIRouter(prefix="/users", tags=["users"])


def _decode_username(segment: str) -> str:
    """The name a ``{username}`` segment stands for: ``~0`` is ``~``, ``~1`` is ``/``, ``~2`` is ``.``, ``~3`` is ``-``."""
    return sub(r"~[0-3]", lambda match: {"~0": "~", "~1": "/", "~2": ".", "~3": "-"}[match[0]], segment)


# A username may hold anything. Escaped, it stays one path segment and can never be read as one of the routes below a user.
Username = Annotated[str, AfterValidator(_decode_username)]


# ── Schemas ─────────────────────────────────────────────────────────


def _fits_bcrypt(code: str) -> str:
    if password_exceeds_bcrypt_limit(code):
        raise ValueError("a recovery code holds at most 72 bytes")
    return code


# The widths are the columns' (`model.py`): PostgreSQL refuses a longer value or a number past 32 bits, SQLite stores them.
DB_INT_MAX = 2**31 - 1
DbInt = Annotated[int, Field(ge=-DB_INT_MAX - 1, le=DB_INT_MAX)]
Name = Annotated[str, Field(max_length=256)]
Language = Annotated[str, Field(max_length=2)]
RecoveryCode = Annotated[str, AfterValidator(_fits_bcrypt)]


class CreateUserRequest(BaseModel):
    username: Name
    password: str
    roles: List[str] = Field(default_factory=lambda: ["reader"])
    email: Optional[Name] = None
    theme: str = "light"
    language: Language = "en"
    totp_secret: Optional[Name] = None
    totp_recovery_codes: Optional[List[RecoveryCode]] = None
    method: str = "manual"
    admin: bool = False


class UpdateUserRequest(BaseModel):
    password: Optional[str] = None
    theme: Optional[str] = None
    old_username: Optional[Name] = None
    email: Optional[Name] = None
    totp_secret: Optional[Name] = None
    totp_recovery_codes: Optional[List[RecoveryCode]] = None
    method: Optional[str] = None
    language: Optional[Language] = None


def _canonical_ip(value: Any) -> Any:
    """One spelling per address: an IPv6 one with a dotted IPv4 tail can be 45 characters, its canonical text at most 39."""
    try:
        return normalize_ip(value)
    except ValueError:
        return value


class LoginRequest(BaseModel):
    ip: Annotated[str, BeforeValidator(_canonical_ip), Field(max_length=39)]
    user_agent: str


# Cut to the column, not refused: the key only counts failures, and the UI refuses every login its throttle cannot check.
# pydantic reads the validator's signature, which `operator.itemgetter` has none of.
ThrottleUsername = Annotated[str, Field(max_length=1024), AfterValidator(lambda username: username[:256])]  # noqa: FURB118


class LoginThrottleCheckRequest(BaseModel):
    # The UI owns the policy (LOGIN_* settings live in its environment) and sends it along with the keys.
    username: ThrottleUsername
    ip: str = Field(max_length=45)
    max_attempts: int = Field(ge=1, le=DB_INT_MAX)
    window: int = Field(ge=1, le=DB_INT_MAX)
    lockout: int = Field(ge=1, le=DB_INT_MAX)


class LoginThrottleFailureRequest(BaseModel):
    username: ThrottleUsername
    ip: str = Field(max_length=45)
    retention: int = Field(ge=1, le=DB_INT_MAX)


class LoginThrottleClearRequest(BaseModel):
    username: ThrottleUsername


class RecoveryCodeUseRequest(BaseModel):
    hashed_code: str


class TotpUseRequest(BaseModel):
    totp_secret: str
    counter: int = Field(ge=-(2**63), le=2**63 - 1)


class RecoveryCodesRefreshRequest(BaseModel):
    codes: List[RecoveryCode]


class UpdatePreferencesRequest(BaseModel):
    # Deliberately not Dict[str, bool]: the store is a generic per-user KV, and a feature
    # key holds whatever shape that feature needs. DataTables ids still send a bool map.
    value: Any


class AccessRequest(BaseModel):
    session_id: DbInt


class CreateWebauthnCredentialRequest(BaseModel):
    credential_id: str = Field(max_length=512)
    user_handle: str = Field(max_length=128)
    public_key: str
    name: Name
    sign_count: DbInt = 0
    transports: Optional[List[str]] = None
    device_type: Optional[str] = Field(None, max_length=32)
    backed_up: bool = False

    @field_validator("transports")
    @classmethod
    def _transports_fit(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        # Stored as one comma-joined column.
        if value and len(",".join(value)) > 128:
            raise ValueError("transports hold at most 128 characters in all")
        return value


class UpdateWebauthnCredentialRequest(BaseModel):
    name: Optional[Name] = None
    sign_count: Optional[DbInt] = None
    last_used: Optional[datetime] = None


# ── Helpers ─────────────────────────────────────────────────────────


def _error(message: str, default: int = 400) -> JSONResponse:
    if "not found" in message.lower() or "doesn't exist" in message.lower():
        default = 404
    elif "read-only" in message.lower() or "already exists" in message.lower():
        default = 409
    return JSONResponse(status_code=default, content={"status": "error", "message": message})


def _password_hash(password: str) -> Union[bytes, JSONResponse]:
    """What ``bw_ui_users.password`` stores: always a bcrypt hash, never the password itself.

    A value that already is a bcrypt hash passes through -- that is what the UI's own callers
    send (routes/setup.py, routes/profile.py, utils/gunicorn.conf.py, and routes/login.py, which
    posts the stored hash back on every login). Anything else is a plaintext password: it gets
    the same rules the UI enforces before hashing, then it is hashed here. Storing it verbatim
    made the UI login fail with a 500 (``checkpw`` raises ``Invalid salt`` on a non-hash).
    """
    if is_bcrypt_hash(password):
        return password.encode("utf-8")
    if password_exceeds_bcrypt_limit(password):
        return _error(f"The password is too long: bcrypt reads at most 72 bytes, this one is {len(password.encode('utf-8'))} bytes.")
    if not USER_PASSWORD_RX.match(password):
        return _error(
            "The password is not strong enough: at least 8 characters, including 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character."
        )
    return gen_password_hash(password)


def _serialize_webauthn_credential(credential: dict) -> dict:
    """JSON-safe copy of a credential dict (datetimes -> ISO strings)."""
    data = {**credential}
    for key in ("creation_date", "last_used"):
        if data.get(key) is not None:
            data[key] = data[key].isoformat()
    return data


# ── Endpoints ───────────────────────────────────────────────────────


# ── Login throttle ──────────────────────────────────────────────────
#
# State behind the Web UI's per-IP / per-username login lock (`bw_ui_login_failures`). Keys travel in
# the body, never the path: an unknown username is counted too, and a username can hold any character.
# Declared before the `/{username}/...` routes so a static path is never read as a username.


@router.post("/login-throttle/check", dependencies=[Depends(guard)])
def check_login_throttle(req: LoginThrottleCheckRequest) -> JSONResponse:
    """Seconds the attempt stays locked (0 = not locked). A lock is a verdict, so it is a 200."""
    try:
        remaining = get_db().get_ui_login_lock(req.username, req.ip, max_attempts=req.max_attempts, window=req.window, lockout=req.lockout)
    except Exception as e:
        # Driver exceptions can embed the connection credentials: the type only.
        return JSONResponse(status_code=500, content={"status": "error", "message": f"Couldn't read the login failures ({type(e).__name__})"})
    return JSONResponse(status_code=200, content={"status": "success", "remaining": remaining})


@router.post("/login-throttle/failures", dependencies=[Depends(guard)])
def record_login_failure(req: LoginThrottleFailureRequest) -> JSONResponse:
    """Count one failed login and prune the failures older than ``retention`` seconds."""
    ret = get_db().add_ui_login_failure(req.username, req.ip, retention=req.retention)
    if ret:
        return JSONResponse(status_code=409 if "read-only" in ret else 500, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.post("/login-throttle/clear", dependencies=[Depends(guard)])
def clear_login_failures(req: LoginThrottleClearRequest) -> JSONResponse:
    """Forget the failures of a username, once it completed a login."""
    ret = get_db().clear_ui_login_failures(req.username)
    if ret:
        return JSONResponse(status_code=409 if "read-only" in ret else 500, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.get("", dependencies=[Depends(guard)])
def get_admin_user(auth: bool = False) -> JSONResponse:
    """Get the first admin user. Returns 404 if no admin exists."""
    user = get_db().get_ui_user(as_dict=True)
    if not user:
        return JSONResponse(status_code=404, content={"status": "error", "message": "No admin user found"})

    if not auth:
        user = {k: v for k, v in user.items() if k not in ("password", "recovery_codes", "totp_secret")}

    # Serialize datetime fields
    for field in ("creation_date", "update_date"):
        if field in user and hasattr(user[field], "isoformat"):
            user[field] = user[field].isoformat()

    # Decode password bytes to str when returning auth data
    if auth and "password" in user and isinstance(user.get("password"), bytes):
        user["password"] = user["password"].decode("utf-8")

    return JSONResponse(status_code=200, content={"status": "success", "user": user})


@router.post("", dependencies=[Depends(guard)])
def create_user(req: CreateUserRequest) -> JSONResponse:
    """Create a new UI user. ``password`` is a plaintext password or a bcrypt hash."""
    password = _password_hash(req.password)
    if isinstance(password, JSONResponse):
        return password
    ret = get_db().create_ui_user(
        username=req.username,
        password=password,
        roles=req.roles,
        email=req.email,
        theme=req.theme,
        language=req.language,
        totp_secret=req.totp_secret,
        totp_recovery_codes=req.totp_recovery_codes,
        method=req.method,
        admin=req.admin,
    )
    if ret:
        code = 400 if "already exists" in ret or "read-only" in ret or "doesn't exist" in ret or ret.startswith("Invalid") else 500
        return JSONResponse(status_code=code, content={"status": "error", "message": ret})
    return JSONResponse(status_code=201, content={"status": "success"})


@router.get("/{username}", dependencies=[Depends(guard)])
def get_user(username: Username, auth: bool = False) -> JSONResponse:
    """Get a UI user by username. Set auth=True to include password hash."""
    user = get_db().get_ui_user(username=username, as_dict=True)
    if not user:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"User {username} not found"})

    if auth:
        # Return full user data including auth fields
        user_data = dict(user)
        # Decode password bytes to str for JSON serialization
        if "password" in user_data and isinstance(user_data.get("password"), bytes):
            user_data["password"] = user_data["password"].decode("utf-8")
    else:
        # Sanitize sensitive fields
        user_data = {k: v for k, v in user.items() if k not in ("password", "recovery_codes", "totp_secret")}

    if "creation_date" in user_data:
        user_data["creation_date"] = user_data["creation_date"].isoformat()
    if "update_date" in user_data:
        user_data["update_date"] = user_data["update_date"].isoformat()
    return JSONResponse(status_code=200, content={"status": "success", "user": user_data})


@router.patch("/{username}", dependencies=[Depends(guard)])
def update_user(username: Username, req: UpdateUserRequest) -> JSONResponse:
    """Update a UI user's profile, password, theme, or TOTP settings."""
    db = get_db()

    user = db.get_ui_user(username=req.old_username or username, as_dict=True)
    if not user:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"User {username} not found"})

    password = _password_hash(req.password) if req.password else user["password"]
    if isinstance(password, JSONResponse):
        return password

    ret = db.update_ui_user(
        username=username,
        password=password,
        # An explicit null means "clear the secret" (that is how the UI disables 2FA); only an
        # absent field falls back to the stored value.
        totp_secret=req.totp_secret if "totp_secret" in req.model_fields_set else user.get("totp_secret"),
        theme=req.theme or user.get("theme", "light"),
        old_username=req.old_username,
        email=req.email if req.email is not None else user.get("email"),
        totp_recovery_codes=req.totp_recovery_codes,
        method=req.method or user.get("method", "manual"),
        language=req.language or user.get("language", "en"),
    )
    if ret:
        code = 400 if "read-only" in ret or "doesn't exist" in ret or ret.startswith("Invalid") else 500
        return JSONResponse(status_code=code, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.get("/{username}/sessions", dependencies=[Depends(guard)])
def get_user_sessions(username: Username, current_session_id: Optional[DbInt] = None) -> JSONResponse:
    """List active sessions for a user."""
    sessions = get_db().get_ui_user_sessions(username, current_session_id)

    for s in sessions:
        if "creation_date" in s:
            s["creation_date"] = s["creation_date"].isoformat() if hasattr(s["creation_date"], "isoformat") else str(s["creation_date"])
        if "last_activity" in s:
            s["last_activity"] = s["last_activity"].isoformat() if hasattr(s["last_activity"], "isoformat") else str(s["last_activity"])

    return JSONResponse(status_code=200, content={"status": "success", "sessions": sessions})


@router.delete("/{username}/sessions", dependencies=[Depends(guard)])
def delete_user_sessions(username: Username, keep_session_id: Optional[DbInt] = None) -> JSONResponse:
    """Delete a user's sessions, keeping only ``keep_session_id`` (all of them when omitted)."""
    ret = get_db().delete_ui_user_old_sessions(username, keep_session_id=keep_session_id)
    if ret:
        return JSONResponse(status_code=404 if "doesn't exist" in ret else 500, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.delete("/{username}/sessions/{session_id}", dependencies=[Depends(guard)])
def delete_user_session(username: Username, session_id: DbInt) -> JSONResponse:
    """Delete one session row of a user, once that session has ended (the UI calls it at logout)."""
    ret = get_db().delete_ui_user_session(username, session_id)
    if ret:
        return JSONResponse(status_code=400 if "read-only" in ret else 500, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.post("/{username}/login", dependencies=[Depends(guard)])
def mark_user_login(username: Username, req: LoginRequest) -> JSONResponse:
    """Mark a login event and return a session ID."""
    ret = get_db().mark_ui_user_login(username, datetime.now().astimezone(), req.ip, req.user_agent)
    if isinstance(ret, str):
        return JSONResponse(status_code=404 if "doesn't exist" in ret else 500, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success", "session_id": ret})


@router.post("/{username}/recovery-codes/refresh", dependencies=[Depends(guard)])
def refresh_recovery_codes(username: Username, req: RecoveryCodesRefreshRequest) -> JSONResponse:
    """Regenerate recovery codes for a user."""
    ret = get_db().refresh_ui_user_recovery_codes(username, req.codes)
    if ret:
        return JSONResponse(status_code=404 if "doesn't exist" in ret else 500, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.post("/{username}/recovery-codes/use", dependencies=[Depends(guard)])
def use_recovery_code(username: Username, req: RecoveryCodeUseRequest) -> JSONResponse:
    """Validate and consume a recovery code."""
    ret = get_db().use_ui_user_recovery_code(username, req.hashed_code)
    if ret:
        # A read-only database is a 409, not a 5xx: the caller has to tell "nothing can be written
        # right now" apart from "the API is down", and `ApiUnavailableError` covers both 5xx and an
        # unreachable API. The UI keeps a valid recovery code usable on the first, never the second.
        # `_error()` above maps read-only to 409 too, but its other rules differ from this route's
        # (a missing user is a 404 there, a 400 here) -- do not collapse the two without checking
        # what `src/ui/app/routes/totp.py` reads back from each status.
        if "read-only" in ret:
            code = 409
        elif "Invalid" in ret or "doesn't exist" in ret:
            code = 400
        else:
            code = 500
        return JSONResponse(status_code=code, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


@router.post("/{username}/totp/use", dependencies=[Depends(guard)])
def use_totp_counter(username: Username, req: TotpUseRequest) -> JSONResponse:
    """Consume a TOTP counter once, so the same code cannot be replayed on another UI worker.

    A refusal is not an error: it is the replay defence firing, and the caller distinguishes it
    from an outage by the 200 plus ``consumed: false``.
    """
    db = get_db()
    consumed = db.use_ui_user_totp(username, req.totp_secret, req.counter)
    # `readonly` rides along deliberately. A refusal means either "already spent" or "nothing can be
    # written at all", and only the database knows which; asking a second endpoint would race its own
    # answer, and the UI's `readonly` probe reports True whenever the API itself is unreachable —
    # which would turn an outage into a free replay window.
    return JSONResponse(status_code=200, content={"status": "success", "consumed": consumed, "readonly": db.readonly})


# ── WebAuthn credentials ───────────────────────────────────────────
#
# Only public material transits here: credential IDs, COSE public keys and metadata. The private
# key never leaves the authenticator, and the ceremonies themselves run in the UI.


@router.get("/webauthn-credentials/{credential_id}", dependencies=[Depends(guard)])
def resolve_webauthn_credential(credential_id: str) -> JSONResponse:
    """Resolve a credential ID to its owner.

    Passwordless login carries a credential ID but no username, so the owner has to be looked up
    from the credential itself before the assertion can be verified.
    """
    credential = get_db().get_ui_user_webauthn_credential(credential_id, as_dict=True)
    if not credential:
        return _error("Credential not found", 404)
    return JSONResponse(status_code=200, content={"status": "success", "credential": _serialize_webauthn_credential(credential)})


@router.get("/{username}/webauthn-credentials", dependencies=[Depends(guard)])
def get_user_webauthn_credentials(username: Username) -> JSONResponse:
    """List the WebAuthn credentials registered by a user."""
    credentials = get_db().get_ui_user_webauthn_credentials(username, as_dict=True)
    return JSONResponse(status_code=200, content={"status": "success", "credentials": [_serialize_webauthn_credential(c) for c in credentials]})


@router.post("/{username}/webauthn-credentials", dependencies=[Depends(guard)])
def create_user_webauthn_credential(username: Username, req: CreateWebauthnCredentialRequest) -> JSONResponse:
    """Register a WebAuthn credential the UI has already verified."""
    ret = get_db().create_ui_user_webauthn_credential(
        username,
        credential_id=req.credential_id,
        user_handle=req.user_handle,
        public_key=req.public_key,
        sign_count=req.sign_count,
        transports=req.transports,
        device_type=req.device_type,
        backed_up=req.backed_up,
        name=req.name,
    )
    if ret:
        return _error(ret)
    return JSONResponse(status_code=201, content={"status": "success"})


@router.patch("/{username}/webauthn-credentials/{credential_id}", dependencies=[Depends(guard)])
def update_user_webauthn_credential(username: Username, credential_id: str, req: UpdateWebauthnCredentialRequest) -> JSONResponse:
    """Rename a credential, or record the sign count and last use after a successful ceremony."""
    db = get_db()

    credential = db.get_ui_user_webauthn_credential(credential_id, as_dict=True)
    if not credential or credential["username"] != username:
        return _error("Credential not found", 404)

    ret = db.update_ui_user_webauthn_credential(credential_id, name=req.name, sign_count=req.sign_count, last_used=req.last_used)
    if ret:
        return _error(ret)
    return JSONResponse(status_code=200, content={"status": "success"})


@router.delete("/{username}/webauthn-credentials/{credential_id}", dependencies=[Depends(guard)])
def delete_user_webauthn_credential(username: Username, credential_id: str) -> JSONResponse:
    """Delete one of a user's WebAuthn credentials."""
    ret = get_db().delete_ui_user_webauthn_credential(username, credential_id)
    if ret:
        return _error(ret)
    return JSONResponse(status_code=200, content={"status": "success"})


# ── Preferences ────────────────────────────────────────────────────


@router.get("/{username}/preferences/{key}", dependencies=[Depends(guard)])
def get_user_preferences(username: Username, key: str) -> JSONResponse:
    """Get one of a user's stored preferences."""
    prefs = get_db().get_ui_user_preference(username, key)
    return JSONResponse(status_code=200, content={"status": "success", "preferences": prefs})


@router.patch("/{username}/preferences/{key}", dependencies=[Depends(guard)])
def update_user_preferences(username: Username, key: Name, req: UpdatePreferencesRequest) -> JSONResponse:
    """Set one of a user's stored preferences."""
    ret = get_db().set_ui_user_preference(username, key, req.value)
    if ret:
        return JSONResponse(status_code=400, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


# ── Access Tracking ────────────────────────────────────────────────


@router.post("/{username}/access", dependencies=[Depends(guard)])
def mark_user_access(username: Username, req: AccessRequest) -> JSONResponse:
    """Record user activity timestamp for a session."""
    from datetime import datetime

    ret = get_db().mark_ui_user_access(req.session_id, datetime.now().astimezone())
    if ret:
        return JSONResponse(status_code=400, content={"status": "error", "message": ret})
    return JSONResponse(status_code=200, content={"status": "success"})


# ── Permissions ────────────────────────────────────────────────────


@router.get("/{username}/permissions", dependencies=[Depends(guard)])
def get_user_permissions(username: Username) -> JSONResponse:
    """Get all permissions for a user (aggregated from all roles)."""
    db = get_db()
    user = db.get_ui_user(username=username)
    if not user:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"User {username} not found"})
    permissions = []
    for role in getattr(user, "roles", []):
        permissions.extend(db.get_ui_role_permissions(role.role_name))
    return JSONResponse(status_code=200, content={"status": "success", "permissions": permissions})
