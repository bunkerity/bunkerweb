"""A NUL byte in a request: PostgreSQL holds none in text, and nothing this API takes can mean one."""

from contextlib import suppress
from json import loads

from fastapi import HTTPException, Request, params


async def refuse_nul(request: Request) -> None:
    """Answer 400 to a NUL byte in the path, the query string, a declared JSON body or form field. Uploaded file contents are not read."""
    values = [*request.path_params.values(), *request.query_params.multi_items()]
    # This runs before authentication, so it reads only what FastAPI has already read by then: the body the route declares, the same way.
    # A route that reads the body itself checks what it takes from it.
    field = getattr(request.scope.get("route"), "body_field", None)
    if field is not None:
        if isinstance(field.field_info, params.Form):
            values += [(key, value if isinstance(value, str) else value.filename) for key, value in (await request.form()).multi_items()]
        else:
            body = await request.body()
            # Only a body that can hold one is decoded: a raw NUL byte, or its JSON escape.
            if b"\x00" in body or b"\\u0000" in body:
                # Not JSON: the route refuses it.
                with suppress(ValueError, RecursionError):
                    values.append(loads(body))

    # A stack, not recursion: the depth of the body is the caller's choice.
    while values:
        value = values.pop()
        if isinstance(value, str):
            if "\x00" in value:
                raise HTTPException(status_code=400, detail="NUL bytes are not accepted")
        elif isinstance(value, dict):
            values.extend(value)
            values.extend(value.values())
        elif isinstance(value, (list, tuple)):
            values.extend(value)
