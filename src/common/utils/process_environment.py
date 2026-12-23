"""Replace the whole process environment in one step.

`os.environ[name] = value` and `del` call `setenv` and `unsetenv`, and glibc searches its whole list for each; `os.environ.clear()` also
copies the key list once per key. At the 90,000 variables of 200 services that cost two minutes per job.
"""

import ctypes
import os
from itertools import accumulate
from typing import List, Mapping, Tuple

# What was handed to libc. Never freed: C code may hold a pointer `getenv` returned, and libc itself never frees what `setenv` copied.
# shortcut: grows by one environment per call. A worker child runs one job (`--max-tasks-per-child=1`) and `bwcli` one command; free old ones if a process ever loops on this.
_PUBLISHED: List[Tuple[ctypes.Array, ctypes.Array]] = []


def replace_environment(env: Mapping[str, str]) -> None:
    """Leave `os.environ`, `os.environb` and the C environment as `os.environ.clear()` then `os.environ.update(env)` would."""
    target = os.environ
    # `os.environ` keeps its bytes in the private `_data`, which `os.environb` shares: writing there is the only way to skip `setenv`.
    data = getattr(target, "_data", None)
    try:
        pointer = ctypes.c_void_p.in_dll(ctypes.CDLL(None), "environ")
    except (OSError, ValueError):
        pointer = None
    if data is None or pointer is None:
        target.clear()
        target.update(env)
        return

    encoded = {}
    for name, value in env.items():
        key, raw = target.encodekey(name), target.encodevalue(value)
        if not key or b"=" in key:
            raise ValueError("illegal environment variable name")
        if b"\0" in key or b"\0" in raw:
            raise ValueError("embedded null byte")
        encoded[key] = raw

    # What C code set itself is unknown to `os.environ`, so `clear()` leaves it: so does this, unless `env` sets the name too.
    entries = []
    address = pointer.value
    while address and (entry := ctypes.c_char_p.from_address(address).value) is not None:
        name = entry.partition(b"=")[0]
        if name not in data and name not in encoded:
            entries.append(entry)
        address += ctypes.sizeof(ctypes.c_char_p)
    entries += [key + b"=" + raw for key, raw in encoded.items()]

    # One buffer of NUL-ended strings, and the NULL-ended array of their addresses. libc may edit the array (`setenv`, `unsetenv`).
    block = ctypes.create_string_buffer(b"\0".join(entries))
    addresses = list(accumulate((len(entry) + 1 for entry in entries), initial=ctypes.addressof(block)))[:-1]
    array = (ctypes.c_void_p * (len(entries) + 1))(*addresses)
    _PUBLISHED.append((array, block))
    pointer.value = ctypes.addressof(array)
    data.clear()
    data.update(encoded)
