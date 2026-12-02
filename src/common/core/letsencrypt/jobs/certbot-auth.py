#!/usr/bin/env python3

from os import getenv, sep
from os.path import join
from sys import exit as sys_exit, path as sys_path
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from Database import Database  # type: ignore
from logger import getLogger  # type: ignore
from API import API  # type: ignore

LOGGER = getLogger("LETS-ENCRYPT.AUTH")
# `status` is this script's EXIT CODE and nothing else. It used to double as the tuple slot
# api.request() returns the HTTP status in, so a successful push left it at 200 and the hook
# exited 200 -- certbot's manual plugin does not abort on that (it only logs
# "reported error code %d", display/ops.py:266), but it warned on every successful issuance
# and made a real failure indistinguishable from a success at the one place that reports it.
status = 0


def describe_api_error(http_status, resp) -> str:
    detail = f"status = {resp.get('status')}, msg = {resp.get('msg')}" if isinstance(resp, dict) else f"body = {str(resp)[:200]!r}"
    return f"HTTP {http_status}, {detail}"


try:
    # Get env vars
    token = getenv("CERTBOT_TOKEN", "")
    validation = getenv("CERTBOT_VALIDATION", "")
    db = Database(LOGGER, sqlalchemy_string=getenv("DATABASE_URI"))

    instances = db.get_instances(with_credential=True)

    LOGGER.info(f"Sending challenge to {len(instances)} instances")
    for instance in instances:
        api = API.try_from_instance(instance, logger=LOGGER)
        if api is None:
            continue  # an instance row with an unusable port, logged: the others still get served
        sent, err, resp_status, resp = api.request("POST", "/lets-encrypt/challenge", data={"token": token, "validation": validation})
        if not sent:
            status = 1
            LOGGER.error(f"Can't send API request to {api.endpoint}/lets-encrypt/challenge : {err}")
        elif resp_status != 200:
            status = 1
            LOGGER.error(f"Error while sending API request to {api.endpoint}/lets-encrypt/challenge : {describe_api_error(resp_status, resp)}")
        else:
            LOGGER.info(f"Successfully sent API request to {api.endpoint}/lets-encrypt/challenge")
except BaseException as e:
    status = 1
    LOGGER.debug(format_exc())
    LOGGER.error(f"Exception while running certbot-auth.py :\n{e}")

sys_exit(status)
