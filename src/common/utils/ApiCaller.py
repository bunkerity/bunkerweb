#!/usr/bin/env python3

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import suppress
from copy import deepcopy
from inspect import signature
from io import BytesIO
from os import getenv, sep
from os.path import join, realpath
from sys import path as sys_path
from tarfile import TarFile, open as tar_open
from time import sleep
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple, Union
from urllib.parse import urlsplit

# Update system path for dependencies
for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from API import API  # type: ignore
from logger import getLogger
from reload_outcome import NOT_ATTEMPTED_REPLY  # type: ignore

# An instance serialises its push swaps and reloads on one lock and answers 503 while it is held, so
# a 503 means healthy but busy, not broken. Two reloads reaching the same instance at once is normal
# (the worker's debounced round, plus a job that asks for a reload), and a config test on a CRS-heavy
# configuration outlasts the lock wait, so the loser has to try again rather than be reported as a
# failed push. A dead instance answers with a connection error instead, so this delays nothing real.
BUSY_STATUS = 503
BUSY_ATTEMPTS = 3
BUSY_RETRY_DELAY = 2

# What `POST /reload?hot=yes` answers when the running workers took the change (`src/bw/lua/bunkerweb/api.lua`).
APPLIED_WITHOUT_RELOAD = "settings applied without a reload"


def hot_apply_argument() -> str:
    """What the control plane adds to the reload it asks for: the instance may then take the change without reloading.

    An instance that cannot reloads, and one that predates the argument ignores it. `HOT_APPLY=no` on the worker turns it off.
    """
    return "" if getenv("HOT_APPLY", "yes").strip().lower() == "no" else "&hot=yes"


def log_apply_outcome(responses, logger) -> Optional[str]:
    """Say, per instance that answered success, whether it applied the change or reloaded and why.

    Returns the line for the run row when at least one instance applied it, None when every instance reloaded.
    """
    applied, reloaded = [], []
    for host, answer in sorted((responses or {}).items()):
        if not isinstance(answer, dict) or answer.get("status") != "success":
            continue
        if answer.get("msg") == APPLIED_WITHOUT_RELOAD:
            applied.append(host)
            logger.info(f"{host} applied the change without a reload")
            continue
        reason = " ".join(str(answer.get("reload_reason") or "").split())[:160] or "no reason given, see its log"
        reloaded.append(f"{host} ({reason})")
        logger.info(f"{host} reloaded: {reason}")
    if not applied:
        return None
    line = f"Applied without a reload on {', '.join(applied)}"
    return f"{line}; reloaded: {', '.join(reloaded)}" if reloaded else line


def _worth_resending(body) -> bool:
    """Whether a 503 can go away by itself. An instance also answers it when a reload's own check ran out of its time budget
    (`reload not attempted: ...`): that ends the same way every time, unless the swap lock wait used part of the budget."""
    message = str(body.get("msg") or "") if isinstance(body, dict) else ""
    return not message.startswith(NOT_ATTEMPTED_REPLY) or "swap lock wait" in message


def _without(skip: Callable[[str], bool]):
    """`tarfile` filter: drop the regular files whose base name `skip` says are not to be published."""

    def keep(info):
        return None if info.isreg() and skip(info.name.rsplit("/", 1)[-1]) else info

    return keep


def _accepts_write_timeout(api) -> bool:
    """Whether this API client's request() takes a write_timeout, checked rather than assumed.

    A client that takes arbitrary keywords counts: it forwards what it is given.
    """
    try:
        params = signature(api.request).parameters
    except (AttributeError, TypeError, ValueError):
        return False
    return "write_timeout" in params or any(param.kind is param.VAR_KEYWORD for param in params.values())


def folder_push_timeout(min_timeout: int, service_count: int) -> Tuple[int, int]:
    """Connect and read budgets for a folder upload.

    The read budget grows with the number of services, because that is what makes the archive big,
    and only that derived value is capped: a caller that blocks on several folder pushes at once
    stalls for as long as the slowest one. An explicit floor is caller intent and is not subject to
    the cap, otherwise the documented minimum silently hands back less than what was configured.
    The connect budget stays short so a host that never answers still fails fast.
    """
    return (5, max(min_timeout, min(120, max(1, 3 * service_count))))


def _hostname(api: API) -> str:
    # Extract hostname from endpoint (supports http and https)
    try:
        return urlsplit(api.endpoint).hostname or api.endpoint
    except Exception:
        return api.endpoint.replace("http://", "").replace("https://", "").split(":")[0]


def unreachable_details(hosts) -> dict:
    """Keep the success shape intact and pass the names through clients that only read message."""
    if not hosts:
        return {}
    names = sorted(hosts)
    return {"unreachable": names, "message": f"Instances not reached: {', '.join(names)}"}


def instance_replies(responses, hosts) -> dict:
    """Ping and runtime bans are hostname maps, with no reserved key for metadata."""
    replies = dict(responses or {})
    for host in hosts or ():
        replies.setdefault(host, {"status": "error", "msg": "Instance not reached"})
    return replies or {"status": "error", "msg": "internal error"}


class ApiCaller:
    def __init__(self, apis: Optional[List[API]] = None, *, unreachable: Optional[set[str]] = None):
        self.apis = apis or []
        # A management request can include several sends. Keep misses across the batch, never in the replies.
        self.unreachable = unreachable
        # The name of the publication the caller is making (the uploads of a push, then its reload), set by push-configs and the
        # worker. An instance refuses every other reload from the first upload until this one's reload answered (api.lua).
        self.publication: Optional[str] = None
        # Set by a caller whose next reload has to be a real one (a put-back): it then never asks for an apply.
        self.must_reload = False
        self.__logger = getLogger("API.CALLER")

    def send_to_apis(
        self,
        method: Union[Literal["POST"], Literal["GET"]],
        url: str,
        files: Optional[Dict[str, BytesIO]] = None,
        data: Optional[Dict[str, Any]] = None,
        timeout=(5, 10),
        response: bool = False,
        write_timeout: Optional[int] = None,
    ) -> Tuple[bool, Optional[Dict[str, Any]]]:
        def send_request(api, files):
            # Left out unless the client actually takes it, so an API client without the argument
            # keeps working instead of raising TypeError, which the executor below would swallow
            # into a failed send and turn into "every instance is down". The socket then carries the
            # connect budget through the body write, which is the behaviour that predates it.
            extra = {"write_timeout": write_timeout} if write_timeout is not None and _accepts_write_timeout(api) else {}

            for attempt in range(1, BUSY_ATTEMPTS + 1):
                if attempt > 1:
                    sleep(BUSY_RETRY_DELAY)
                    # Defence in depth rather than a live fix: this class deepcopies the files
                    # before handing them over, so the previous attempt consumed a copy and left
                    # these at zero. Drop that copy -- the obvious thing to do for a multi-MB
                    # archive -- and without this the retry uploads an empty body.
                    for buffer in (files or {}).values():
                        buffer.seek(0)

                sent, err, status, resp = api.request(method, url, files=files, data=data, timeout=timeout, **extra)

                if status != BUSY_STATUS or attempt == BUSY_ATTEMPTS or not _worth_resending(resp):
                    return api, sent, err, status, resp

                self.__logger.warning(
                    f"{api.endpoint}{url} answered {BUSY_STATUS}, the instance is busy applying another change: "
                    f"retrying in {BUSY_RETRY_DELAY}s (attempt {attempt}/{BUSY_ATTEMPTS}) ..."
                )

        ret = self.unreachable is None or (bool(self.apis) and not self.unreachable)
        url = url.lstrip("/")
        # Only what changes or loads the tree is named. An instance that does not know the argument ignores it.
        if self.publication and (files or url.split("?", 1)[0] == "reload"):
            url += f"{'&' if '?' in url else '?'}publication={self.publication}"
        responses = {} if response else None

        if files:
            for buffer in files.values():
                buffer.seek(0, 0)  # Ensure the file pointer is at the beginning

        with ThreadPoolExecutor() as executor:
            future_to_api = {executor.submit(send_request, api, deepcopy(files) if files else None): api for api in self.apis}
            for future in as_completed(future_to_api):
                try:
                    api, sent, err, status, resp = future.result()
                    if not sent:
                        ret = False
                        if self.unreachable is not None:
                            self.unreachable.add(_hostname(api))
                        self.__logger.error(f"Can't send API request to {api.endpoint}{url} : {err}")
                    else:
                        if status != 200:
                            ret = False
                            self.__logger.error(f"Error while sending API request to {api.endpoint}{url} : status = {status}, msg = {resp.get('msg')}")
                        else:
                            self.__logger.info(f"Successfully sent API request to {api.endpoint}{url}")

                        if resp and responses is not None:
                            responses[_hostname(api)] = resp if isinstance(resp, dict) else resp.json()
                except Exception as exc:
                    ret = False
                    if self.unreachable is not None:
                        self.unreachable.add(_hostname(future_to_api[future]))
                    self.__logger.error(f"API request generated an exception: {exc}")

        return ret, responses

    def end_publication(self) -> None:
        """Release every instance the publication may still hold: a push or a put-back that no reload followed.

        Best effort and quiet: the hold expires on its own, and an instance that predates it answers 404.
        """
        if not self.publication or not self.apis:
            return

        def release(api):
            with suppress(Exception):
                api.request("POST", f"publication/release?publication={self.publication}", timeout=(2, 5))

        with suppress(Exception), ThreadPoolExecutor() as executor:
            list(executor.map(release, self.apis))

    def send_files(
        self,
        path: str,
        url: str,
        timeout=(5, 30),
        response: bool = False,
        write_timeout: Optional[int] = None,
        before_send: Optional[Callable[[], None]] = None,
        archive: Optional[Callable[[TarFile], None]] = None,
        skip: Optional[Callable[[str], bool]] = None,
        packed: Optional[Callable[[BytesIO], None]] = None,
    ) -> Union[bool, Tuple[bool, Optional[Dict[str, Any]]]]:
        """Upload a directory as one archive.

        write_timeout is the budget for writing the archive body. It is separate from the timeout
        tuple because the socket carries the connect budget until the body has been written, so a
        large archive over a backpressured link fails on the connect budget however large the read
        budget is. It defaults to the read budget, which is the one already sized for this archive:
        every folder push wants the body to get the time the caller asked for, and the connect
        component stays short so a host that never answers still fails fast.

        before_send runs once, after the archive is built and before the first request. A caller whose
        permission to write to the instances can lapse (the worker's reload lease) checks it there, so
        the check is the last thing before the bytes leave and not before the slow compression. What it
        raises propagates and nothing is sent. Without it nothing changes.

        archive, when given, adds the content to the open archive itself and `path` is then only a label: it is never resolved. A caller that checked a
        directory and must send exactly what it checked (the worker restoring a recovery state) opens it once and passes the walk of that open directory here,
        because a path resolved now may name something else than it did at the check. Without it the archive is `path` resolved, as it always was.

        skip, when given, is called with the base name of every regular file of a resolved `path` and leaves out the ones it is true for. Only the push of the job
        cache passes it (`instance_state.is_internal_cache_name`): the other uploads, plugins included, are sent exactly as they are. An `archive` walks for itself.

        packed writes a complete tar.gz when a capture can share the compressed part of a render between instances.
        """
        if write_timeout is None:
            write_timeout = timeout[1] if isinstance(timeout, (tuple, list)) else timeout

        with BytesIO() as tgz:
            if packed is not None:
                packed(tgz)
            else:
                with tar_open(mode="w:gz", fileobj=tgz, compresslevel=3) as tf:
                    if archive is not None:
                        archive(tf)
                    else:
                        # top-level path may itself be a symlink (resolve it); nested symlinks must stay symlinks (no dereference)
                        tf.add(realpath(path), arcname=".", **({"filter": _without(skip)} if skip is not None else {}))
            tgz.seek(0, 0)
            if before_send is not None:
                before_send()
            files = {"archive.tar.gz": tgz}
            ret = self.send_to_apis("POST", url, files=files, timeout=timeout, response=response, write_timeout=write_timeout)
            if response:
                return ret[0], ret[1]
            return ret[0]
