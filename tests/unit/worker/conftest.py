"""Filesystem setup omitted by the lightweight worker loader."""

import socket
import sys
from types import ModuleType

import pytest

_real_getaddrinfo = socket.getaddrinfo


def offline_getaddrinfo(host, *args, **kwargs):
    """What a host with no DNS answers: an address literal resolves to itself, any name does not resolve, at once.

    `tasks._shares_cache_directory` resolves an instance name on a daemon thread. With a real resolver that thread holds a
    socket for as long as the lookup takes (descriptor counts move) and a name such as `bw-1` may resolve or stall differently on
    every host. A test that wants an address for a name replaces `getaddrinfo` itself.
    """
    if isinstance(host, (bytes, bytearray)):
        host = host.decode("ascii", "replace")
    try:
        socket.inet_pton(socket.AF_INET, host)
    except (OSError, TypeError):
        try:
            socket.inet_pton(socket.AF_INET6, str(host).split("%")[0])
        except (OSError, TypeError):
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known (offline test resolver)") from None
    return _real_getaddrinfo(host, *args, **kwargs)


@pytest.fixture(autouse=True)
def cache_publication_root(tmp_path, monkeypatch):
    from test_delivery_guarantees import TASKS
    from test_execute_job_deferral_reason import TASKS as deferral_tasks
    from test_job_regenerate import TASKS as regenerate_tasks

    # A module that binds `getaddrinfo` when it is loaded (`from socket import getaddrinfo`) keeps the real one: patching `socket`
    # reaches the ones loaded during a test, the three preloaded copies are patched by name.
    monkeypatch.setattr(socket, "getaddrinfo", offline_getaddrinfo)

    # Each lightweight loader can retain its own jobs namespace after restoring
    # sys.modules. Supply every loader used by the worker tests a real root.
    for tasks in (TASKS, deferral_tasks, regenerate_tasks):
        monkeypatch.setattr(tasks, "getaddrinfo", offline_getaddrinfo)
        # One lookup per name is shared by every caller until it returns (`_PENDING_LOOKUPS`): a lookup an earlier test left on its
        # thread would answer this test's name with ITS result, whatever this test put in place of `getaddrinfo`.
        monkeypatch.setattr(tasks, "_PENDING_LOOKUPS", {})
        monkeypatch.setitem(tasks.cache_publication_lock.__wrapped__.__globals__, "CACHE_PATH", tmp_path)
        # A round takes the publication lock beside the state root: a root of its own, never the real /var/lib/bunkerweb.
        monkeypatch.setattr(tasks, "STATE_ROOT", tmp_path / "state-root")


def _row_slot_namespaces():
    """Every namespace that holds the row slots (`instance_state`): the module the tests import, and the one each loaded copy of `tasks.py` took its functions from.

    The lightweight loaders evict their own import when they finish, so a copy of `tasks.py` can hold an `instance_state` that is not the one in `sys.modules`.
    """
    spaces = {}
    candidates = [sys.modules.get("instance_state")]
    for module in list(sys.modules.values()):
        if getattr(module, "__name__", "").startswith("test_"):
            candidates.extend(value for value in list(vars(module).values()) if isinstance(value, ModuleType))
    for candidate in candidates:
        take = getattr(candidate, "take_notice", None)
        space = getattr(take, "__globals__", None)
        if space is not None:
            spaces[id(space)] = space
    return list(spaces.values())


@pytest.fixture(autouse=True)
def empty_row_slots():
    """Every test starts, and ends, with the reason, notice, owed and unkept slots empty: whatever an earlier test left in them is not this test's."""

    def empty():
        for space in _row_slot_namespaces():
            for name in ("_REFUSAL", "_NOTICE", "_OWED", "_UNKEPT"):
                slot = space.get(name)
                if slot is not None:
                    slot.clear()

    empty()
    yield
    empty()
