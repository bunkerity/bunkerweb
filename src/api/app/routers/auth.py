from contextlib import suppress
from datetime import datetime, timezone
from typing import Optional, Tuple

from fastapi import APIRouter, HTTPException, Request, Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from biscuit_auth import BiscuitBuilder, Fact, PrivateKey

from common_utils import get_version  # type: ignore
from ..utils import LOGGER

from ..utils import BISCUIT_PRIVATE_KEY_FILE, check_password, get_api_db
from ..config import api_config
from ..auth.common import get_auth_header, parse_bearer_token, tokens_equal
from ..auth.guard import DUMMY_PASSWORD_HASH

router = APIRouter(prefix="/auth", tags=["auth"])
security = HTTPBasic(auto_error=False)
# Use shared logger instance from utils


@router.post("")
async def login(request: Request, credentials: HTTPBasicCredentials | None = Depends(security)) -> JSONResponse:
    """Authenticate and return a Biscuit token.

    Accepted credential sources (in order):
    - Authorization: Basic <base64(username:password)>
    - Authorization: Bearer <API_TOKEN> (admin override)
    - Form body: username=<u>&password=<p>
    - JSON body: {"username": "...", "password": "..."}
    """

    async def _from_form() -> Optional[Tuple[str, str]]:
        with suppress(Exception):
            form = await request.form()
            u = form.get("username")
            p = form.get("password")
            if u and p:
                return str(u), str(p)
        return None

    async def _from_json() -> Optional[Tuple[str, str]]:
        with suppress(Exception):
            data = await request.json()
            if isinstance(data, dict):
                u = data.get("username")
                p = data.get("password")
                if u and p:
                    return str(u), str(p)
        return None

    authz = get_auth_header(request)
    creds = None
    if credentials is not None:
        # Use FastAPI's HTTPBasic to get username/password
        creds = (credentials.username or "", credentials.password or "")
    is_admin_override = False
    if not creds and tokens_equal(parse_bearer_token(authz), api_config.API_TOKEN):
        is_admin_override = True

    if not creds and not is_admin_override:
        creds = await _from_form() or await _from_json()
        # This body is read here, so the shared NUL check of the request does not see it.
        if creds and any("\x00" in value for value in creds):
            raise HTTPException(status_code=400, detail="NUL bytes are not accepted")
    if not creds and not is_admin_override:
        raise HTTPException(status_code=401, detail="Missing or invalid credentials")

    username: Optional[str] = None
    password: Optional[str] = None
    if creds:
        username, password = creds

    db = get_api_db(log=False)
    if is_admin_override:
        user = await run_in_threadpool(lambda: db.get_api_user(as_dict=True)) or {"username": "admin", "admin": True}
        is_admin = True
    else:
        user = await run_in_threadpool(lambda: db.get_api_user(username=username or "", as_dict=True))
        if not user:
            # Same bcrypt work as for an existing user, so the response time does not reveal which usernames exist.
            await run_in_threadpool(check_password, password or "", DUMMY_PASSWORD_HASH)
            raise HTTPException(status_code=401, detail="Invalid credentials")
        stored_hash = user.get("password") or b""
        if not isinstance(stored_hash, (bytes, bytearray)):
            stored_hash = str(stored_hash or "").encode("utf-8")
        # An empty password is refused too, but only after the same bcrypt check, so every rejected path costs one.
        password_ok = await run_in_threadpool(check_password, password or "", stored_hash)
        if not password or not password_ok:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        is_admin = bool(user.get("admin"))

    perms: set[str] = set()
    is_admin = bool(user.get("admin"))
    fine_grained: list[tuple[str, str, str]] = []
    if is_admin:
        perms.update(["read", "write"])
    else:
        try:
            rows = db.get_api_permissions(username=username)  # type: ignore
        except Exception:
            rows = []
        for row in rows or []:
            name = getattr(row, "permission", "") or ""
            lname = name.lower()
            # The coarse read/write role is inferred from the permission NAME, so every verb a
            # permission is named after has to appear in one of these two lists: a user holding
            # only permissions that match neither ends up with an empty `perms` and is refused at
            # login with "No permissions assigned to user" -- which is what a purge-only web-cache
            # user hit, and what an assign/renew/revoke/clone/download-only user would hit too.
            # Deliberately not "anything that is not read means write": an unmapped route falls
            # back to coarse role authorization (see biscuit.py), so a wrong guess here grants
            # more than the permission names.
            if any(x in lname for x in ("read", "download")):
                perms.add("read")
            if any(x in lname for x in ("create", "update", "delete", "execute", "run", "convert", "export", "purge", "assign", "renew", "revoke", "clone")):
                perms.add("write")
            rtype = getattr(row, "resource_type", "") or ""
            rid = getattr(row, "resource_id", None) or "*"
            fine_grained.append((str(rtype), str(rid), str(name)))

    try:
        priv_hex = BISCUIT_PRIVATE_KEY_FILE.read_text().strip()
        if not priv_hex:
            raise RuntimeError("Biscuit private key not found")
        private_key = PrivateKey(priv_hex)
    except Exception as e:
        LOGGER.error(f"/login: failed to load Biscuit private key: {e}")
        raise HTTPException(status_code=500, detail="Authentication service unavailable")

    client_ip = request.client.host if request.client else "0.0.0.0"
    # Clamp the attacker-controlled Host header to a sane length so it cannot bloat the signed token.
    host = (request.headers.get("host", "bwapi") or "bwapi")[:255]
    token_user = (user.get("username") if isinstance(user, dict) else username) or "user"
    # Build the token block through the biscuit parameter API so untrusted values
    # (Host header, client IP, username) are bound as typed terms and cannot inject
    # additional signed Datalog facts.
    builder = BiscuitBuilder(
        """
        user({user});
        time({time});
        client_ip({client_ip});
        domain({domain});
        version({version});
        """,
        {
            "user": token_user,
            "time": datetime.now(timezone.utc),
            "client_ip": client_ip,
            "domain": host,
            "version": get_version(),
        },
    )

    # API has no role logic; encode read/write under a fixed role name.
    role_name = "api_user"
    if not perms:
        raise HTTPException(status_code=403, detail="No permissions assigned to user")
    # A write-only user is a legitimate case (a purge-only or ban-only account) and used to fall
    # into the "no permissions" branch below, so it could not even log in. The coarse role only
    # decides routes that have no fine-grained mapping (see biscuit.py), so granting write alone
    # gives strictly less than the read+write role a mixed account already gets.
    # Interpolated, not parameterized: both values come from this fixed tuple, never from input.
    role_perms = ", ".join(f'"{perm}"' for perm in ("read", "write") if perm in perms)
    builder.add_code(f"role({{role}}, [{role_perms}]);", {"role": role_name})

    # Embed fine-grained permissions as facts (DB-sourced values, bound as parameters)
    if is_admin:
        builder.add_code("admin(true);")
    else:
        for rtype, rid, pname in fine_grained:
            builder.add_fact(Fact("api_perm({rtype}, {rid}, {pname})", {"rtype": rtype, "rid": rid, "pname": pname}))

    token = builder.build(private_key)
    return JSONResponse(status_code=200, content={"token": token.to_base64()})
