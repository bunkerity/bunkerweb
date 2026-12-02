"""The pure helpers of ``src/api/app/utils.py`` for the router tests that stub the API package's ``utils``.

The router loaders build a fake ``<package>.utils`` with ``get_db`` and ``LOGGER``. The secret-masking and
write-judging helpers the global settings and services routers import are pure, so the honest stub is the real
function (see ``fixtures/api_utils.py``): a loader calls ``add_pure_helpers`` on its stub.
"""

from fixtures.api_utils import load_api_utils

PURE_NAMES = (
    "SECRET_PLACEHOLDER",
    "api_port_refusal",
    "caller_may_write",
    "is_unchanged",
    "masked_setting_keys",
    "redact_secret_settings",
    "secret_setting_ids",
)


def add_pure_helpers(stub) -> None:
    real = load_api_utils()
    for name in PURE_NAMES:
        setattr(stub, name, getattr(real, name))
