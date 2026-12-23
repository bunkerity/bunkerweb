"""Which `method` a create request records: the web UI's objects are `ui`, every other caller's are `api`."""

from typing import Optional

from starlette.requests import Request


def is_ui_caller(request: Request) -> bool:
    """Whether the guard authenticated this request with the shared bearer (``API_TOKEN``), the web UI's credential."""
    state = request.state
    return getattr(state, "auth_admin", False) is True and getattr(state, "auth_credential", None) == "bearer"


def recorded_method(claimed: Optional[str], from_ui: bool) -> str:
    return "ui" if claimed == "ui" and from_ui else "api"
