"""The scheduler settings a job reads in the worker, and how they travel with a dispatch.

The documentation tells the operator to set `DISABLE_CONFIGURATION_TESTING`, `IGNORE_FAIL_SENDING_CONFIG` and `RELOAD_MIN_TIMEOUT` on the
scheduler container, but `push-configs` and the reload that follows a job run in the worker, a container of its own. The scheduler therefore
puts these values in the dispatch (`env`), the API passes them on, and the worker applies the ones it recognises over its own
environment for the length of the run.

This is a fixed list, not a way to inject an environment: a name that is not in `FORWARDED_JOB_ENV` and a value that is not `yes`
or `no` (a duration of 1 to `MAX_RELOAD_READ_TIMEOUT` seconds for `RELOAD_MIN_TIMEOUT`) is dropped at every hop, so a caller of the
dispatch endpoint (or of the broker) cannot set anything else.
"""

from typing import Any, Dict, Mapping, NamedTuple, Optional, Tuple, Union

from common_utils import parse_duration_int  # type: ignore

# The longest read budget a reload is given, whatever the setting or the fleet. The worker holds the reload lease (`RELOAD_LOCK_TTL`, 300 s)
# for the push (5 + 120 + 5 s, `folder_push_timeout`'s own cap) and the reload that follows it: 130 + 120 = 250 s keeps the lease alive,
# which `tests/unit/worker/test_cache_push_timeout.py` pins. It is also the cap `folder_push_timeout` puts on a value derived from the fleet.
MAX_RELOAD_READ_TIMEOUT = 120


class Seconds(NamedTuple):
    """A duration in whole seconds, from 1 to `maximum`; a longer one is capped to it, a shorter or unreadable one is dropped."""

    maximum: int


# name -> accepted values. The yes/no ones are read as `getenv(name, "no").lower() == "yes"` on the receiving side.
FORWARDED_JOB_ENV: Dict[str, Union[frozenset, Seconds]] = {
    "DISABLE_CONFIGURATION_TESTING": frozenset({"yes", "no"}),
    "IGNORE_FAIL_SENDING_CONFIG": frozenset({"yes", "no"}),
    "RELOAD_MIN_TIMEOUT": Seconds(MAX_RELOAD_READ_TIMEOUT),
}

RELOAD_MIN_TIMEOUT = "RELOAD_MIN_TIMEOUT"


def _accepted_value(allowed: Union[frozenset, Seconds], value: Any) -> Tuple[Optional[str], str]:
    """`(normalized value, "")`, or `(None, what was expected)`. A duration above its maximum is returned as the maximum with `"capped"`."""
    text = value.strip().lower() if isinstance(value, str) else None
    if isinstance(allowed, Seconds):
        expected = f"a duration from 1 to {allowed.maximum} seconds"
        if text is None or len(text) > 32:
            return None, expected
        try:
            seconds = parse_duration_int(text, "s")
        except ValueError:
            return None, expected
        if seconds <= 0:
            return None, expected
        return str(min(seconds, allowed.maximum)), "capped" if seconds > allowed.maximum else ""
    return (text, "") if text in allowed else (None, " or ".join(sorted(allowed)))


def accepted_job_env(raw: Any, logger: Optional[Any] = None, origin: str = "job environment") -> Dict[str, str]:
    """The entries of `raw` that are on the list with a valid value, normalized; anything else is dropped and logged."""
    if raw is None or raw == {}:
        return {}
    if not isinstance(raw, Mapping):
        if logger:
            logger.warning(f"Ignoring the {origin}: expected a mapping, got {type(raw).__name__}")
        return {}

    accepted: Dict[str, str] = {}
    for name, value in raw.items():
        allowed = FORWARDED_JOB_ENV.get(name) if isinstance(name, str) else None
        if allowed is None:
            if logger:
                logger.warning(f"Ignoring {str(name)[:64]!r} in the {origin}: only {', '.join(sorted(FORWARDED_JOB_ENV))} can be forwarded to a job")
            continue
        text, note = _accepted_value(allowed, value)
        if text is None:
            if logger:
                logger.warning(f"Ignoring {name} in the {origin}: expected {note}")
            continue
        if note == "capped" and logger:
            logger.warning(f"{name} in the {origin} is above {text} seconds: using {text}")
        accepted[name] = text
    return accepted


def forwarded_job_env(environ: Mapping[str, str], logger: Optional[Any] = None) -> Dict[str, str]:
    """What the scheduler forwards from `environ`: each listed name that is set (an empty value is unset) and valid."""
    return accepted_job_env({name: environ[name] for name in FORWARDED_JOB_ENV if environ.get(name, "").strip()}, logger, "scheduler environment")


def reload_timeout(service_count: int, environ: Mapping[str, str], floor: Tuple[int, int] = (5, 30), logger: Optional[Any] = None) -> Tuple[int, int]:
    """The `(connect, read)` budget of a `POST /reload`: `max(floor, RELOAD_MIN_TIMEOUT, 3 * services)` seconds of read, as 1.6 sized it.

    `floor` is the budget the caller always had, and never goes down. The service term is capped like `folder_push_timeout`'s, the setting
    by `MAX_RELOAD_READ_TIMEOUT`; an unusable setting counts as unset. The connect budget stays the floor's, so a host that never answers fails fast.
    """
    own = environ.get(RELOAD_MIN_TIMEOUT)
    asked = int(accepted_job_env({RELOAD_MIN_TIMEOUT: own} if own else {}, logger, "worker environment").get(RELOAD_MIN_TIMEOUT, 0))
    derived = min(MAX_RELOAD_READ_TIMEOUT, 3 * max(0, service_count))
    return (floor[0], max(floor[1], asked, derived))
