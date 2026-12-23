from API import API  # type: ignore
from ApiCaller import ApiCaller  # type: ignore
from fastapi import HTTPException

from .config import api_config
from .utils import LOGGER, get_db


def get_internal_api() -> API:
    """Dependency that returns the internal NGINX API client."""
    return API(api_config.internal_endpoint, api_config.internal_api_host_header)


def get_instances_api_caller() -> ApiCaller:
    """Build an ApiCaller targeting all known instances from the database."""
    db = get_db(log=False)
    apis = []
    unreachable = set()
    try:
        for inst in db.get_instances(with_credential=True):
            try:
                apis.append(API.from_instance(inst, token=inst.get("credential")))
            except Exception as exc:
                hostname = inst.get("hostname") or "<missing>"
                unreachable.add(hostname)
                LOGGER.warning(f"Skipping instance {hostname} in the broadcast: {exc}")
    except Exception:
        # Fallback to internal API only if DB access fails
        apis.append(API(api_config.internal_endpoint, api_config.internal_api_host_header))
    return ApiCaller(apis, unreachable=unreachable)


def get_api_for_hostname(hostname: str) -> API:
    """Dependency returning a single API client targeting the given hostname."""
    inst = get_db(log=False).get_instance(hostname, with_credential=True)
    if not inst:
        raise HTTPException(status_code=404, detail=f"Instance {hostname} not found")
    api = API.try_from_instance(inst, token=inst.get("credential"), logger=LOGGER)
    if api is None:
        raise HTTPException(status_code=409, detail=f"Instance {hostname} has an unusable API port, correct it in the instance settings")
    return api
