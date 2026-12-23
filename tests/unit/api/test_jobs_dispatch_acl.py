"""`POST /jobs/dispatch` needs the `job_run` permission, through the real guard and the real router.

It runs job files on the workers, yet it had no entry in the Biscuit ACL and fell back to the coarse read/write role: a token
allowed to do any one write (lift a ban, say) could dispatch jobs. The scheduler, the only caller in the product, sends the
shared `API_TOKEN` as a bearer and never reaches the ACL.
"""

import sys
from datetime import datetime, timezone
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from biscuit_auth import BiscuitBuilder, Fact, KeyPair
from fastapi import FastAPI
from fastapi.testclient import TestClient

_APP = Path(__file__).resolve().parents[3] / "src" / "api" / "app"
_PKG = "bw_dispatch_acl"
_API_TOKEN = "scheduler-shared-token"  # nosec B105
_CLIENT = "127.0.0.1"
_VERSION = "1.7.0"
_JOBS = {"jobs": [{"name": "push-configs", "plugin_id": "jobs", "file": "push-configs.py", "path": "/x", "every": "once"}]}


def _module(name, **attrs):
    module = ModuleType(name)
    module.__dict__.update(attrs)
    return module


@pytest.fixture
def api(tmp_path):
    keys = KeyPair()
    public_key_file = tmp_path / "biscuit_public_key"
    public_key_file.write_text(repr(keys.public_key))  # the form gunicorn.conf.py persists

    stubs = {name: _module(name, __path__=[]) for name in (_PKG, f"{_PKG}.auth", f"{_PKG}.routers")}
    stubs[f"{_PKG}.config"] = _module(
        "config", api_config=SimpleNamespace(API_ROOT_PATH="", API_TOKEN=_API_TOKEN, biscuit_ttl_seconds=3600, check_private_ip=True)
    )
    stubs[f"{_PKG}.utils"] = _module(
        "utils", BISCUIT_PUBLIC_KEY_FILE=public_key_file, LOGGER=Mock(), check_password=Mock(return_value=False), get_api_db=Mock(), get_db=Mock()
    )
    celery = Mock()
    stubs[f"{_PKG}.celery_app"] = _module("celery_app", get_celery_app=lambda: celery)
    stubs[f"{_PKG}.schemas"] = import_module("schemas")

    with patch.dict(sys.modules, stubs):
        loaded = {}
        for name in ("auth.common", "auth.biscuit", "auth.guard", "routers.jobs"):
            spec = spec_from_file_location(f"{_PKG}.{name}", _APP.joinpath(*name.split(".")).with_suffix(".py"))
            module = sys.modules[spec.name] = module_from_spec(spec)
            spec.loader.exec_module(module)
            loaded[name] = module
        loaded["auth.biscuit"].get_version = lambda: _VERSION  # the real one reads the installed VERSION file

        app = FastAPI()
        app.include_router(loaded["routers.jobs"].router)
        client = TestClient(app, client=(_CLIENT, 50000))

        def token(*grants, role=("read", "write")):
            """A token as `POST /auth` mints it for a non-admin user holding `grants` (resource_type, resource_id, permission)."""
            builder = BiscuitBuilder(
                "user({user}); time({time}); client_ip({ip}); version({version});",
                {"user": "operator", "time": datetime.now(timezone.utc), "ip": _CLIENT, "version": _VERSION},
            )
            builder.add_code("role({name}, [" + ", ".join(f'"{perm}"' for perm in role) + "]);", {"name": "api_user"})
            for rtype, rid, perm in grants:
                builder.add_fact(Fact("api_perm({rtype}, {rid}, {perm})", {"rtype": rtype, "rid": rid, "perm": perm}))
            return builder.build(keys.private_key).to_base64()

        def dispatch(bearer):
            return client.post("/jobs/dispatch", json=_JOBS, headers={"Authorization": f"Bearer {bearer}"}).status_code

        yield SimpleNamespace(dispatch=dispatch, token=token, celery=celery)


def test_the_scheduler_credential_still_dispatches(api):
    assert api.dispatch(_API_TOKEN) == 202
    api.celery.send_task.assert_called_once()


def test_a_token_holding_job_run_dispatches(api):
    assert api.dispatch(api.token(("jobs", "*", "job_run"))) == 202
    api.celery.send_task.assert_called_once()


@pytest.mark.parametrize(
    "grant",
    [("bans", "*", "ban_created"), ("services", "*", "service_update"), ("jobs", "*", "job_read"), ("jobs", "push-configs", "job_run")],
    ids=["another-write", "a-config-write", "job-read", "job-run-on-one-id"],
)
def test_a_token_holding_something_else_is_refused(api, grant):
    assert api.dispatch(api.token(grant)) == 403
    api.celery.send_task.assert_not_called()


def test_the_path_segment_is_an_action_not_a_resource_id(api):
    """A grant scoped to the id `dispatch` must not open the route, the same as `/jobs/run`."""
    assert api.dispatch(api.token(("jobs", "dispatch", "job_run"))) == 403
    api.celery.send_task.assert_not_called()
