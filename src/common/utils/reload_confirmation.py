#!/usr/bin/env python3
"""Whether the generation of a reload that did not confirm in time became ready afterwards.

Two callers ask it, and they must agree: the `push-configs` job (a full push) and the worker's job-driven cache push
(`worker/tasks.py`). A reload answered `reload failed: timed out waiting for new workers after Ns` proves only that readiness
was never observed inside the window: nginx may have accepted the candidate and be slow to publish readiness (keep it), or it
may have kept its old workers (restore). The answer names its generation and `GET /reload/generation` says whether that one
became ready. Anything unknown (no generation named, a failing probe, the wait running out) is "not ready".
"""

from concurrent.futures import Future, wait as wait_futures
from threading import Thread
from time import monotonic, sleep
from urllib.parse import quote

from instance_state import host_of  # type: ignore
from reload_outcome import is_not_attempted_reply, is_unconfirmed_reply  # type: ignore

# How long to keep asking the instance whether that generation became ready on its own, and how often. A generation that is
# accepted but slow publishes readiness after the reload answered (measured up to 30 s late on a loaded host); one that never
# does is restored, as is one nginx never accepted. The wait is the longer of this and the read timeout declared to the instance
# (`job_env.reload_timeout`, at most 120 s): a fleet large enough to need a longer reload answer also has slower new workers.
READINESS_WAIT = 45
READINESS_POLL = 3


def generation_ready(api, generation: str, budget: float | None = None) -> bool:
    """Ask one instance whether the generation of a reload is serving and published readiness (`GET /reload/generation`).

    `budget` caps the connect and read time at what is left of the caller's wait, so one slow instance cannot hold the
    whole check past it. One request on the instance's own client, not `ApiCaller`: its busy retries multiply the
    budget, and its thread pool is joined when the interpreter exits, which is what an abandoned probe must not be.
    """
    connect, read = 5, 10
    if budget is not None:
        connect, read = min(connect, max(budget, 0.1)), min(read, max(budget, 0.1))
    sent, _err, status, answer = api.request("GET", f"/reload/generation?token={quote(generation, safe='')}", timeout=(connect, read))
    return bool(sent) and status == 200 and isinstance(answer, dict) and answer.get("msg") == "ready"


def ask_in_background(probe, *args) -> Future:
    """Run one probe in a daemon thread: a probe still running when the wait ends never holds the caller's exit.

    A `ThreadPoolExecutor` worker is joined at interpreter exit (`shutdown(wait=False)` does not stop that), so a hung
    request would keep the job alive past its deadline.
    """
    future: Future = Future()

    def run() -> None:
        try:
            future.set_result(probe(*args))
        except BaseException as exc:
            future.set_exception(exc)

    Thread(target=run, daemon=True, name="bw-readiness").start()
    return future


def _wait_for_readiness(pending: dict, *, probe, wait, poll, clock, pause, logger) -> set:
    """The instances of `pending` (`{api: generation}`) that published readiness for their generation before the deadline.

    One deadline for the whole check: the instances are asked at the same time, each probe gets at most what is left of it,
    and a probe that is still running when it ends is abandoned (not waited for) instead of being counted after the fact.
    """
    pending = pending.copy()
    ready: set = set()
    deadline = clock() + wait
    while pending:
        budget = max(deadline - clock(), 0.0)
        asked = {ask_in_background(probe, api, generation, budget): api for api, generation in pending.items()}
        finished, _ = wait_futures(asked, timeout=budget)
        for future in finished:
            api = asked[future]
            try:
                if future.result():
                    del pending[api]
                    ready.add(api)
            except Exception as exc:
                if logger is not None:
                    logger.warning(f"Could not ask {host_of(api)} whether its reload became ready: {exc}")
        if not pending or clock() >= deadline:
            break
        pause(min(poll, max(deadline - clock(), 0.0)))
        if clock() >= deadline:
            break
    return ready


def generations_became_ready(apis, responses: dict, *, read_timeout=0, probe=None, wait=None, poll=None, clock=None, pause=None, logger=None) -> bool:
    """Whether EVERY instance whose reload failed only to confirm later published readiness for THAT reload (a full push).

    All or nothing, as the full push restores everything or keeps everything. A host that never attempted its reload has no
    generation to ask about and is not part of this check: the caller defers it, whatever the other hosts answered. A
    missing generation (an older instance) is "not ready" without waiting.
    """
    pending = {}
    for api in apis:
        answer = responses.get(host_of(api))
        if (isinstance(answer, dict) and answer.get("status") == "success") or is_not_attempted_reply(answer):
            continue
        generation = answer.get("generation") if isinstance(answer, dict) else None
        if not generation:
            return False
        pending[api] = generation
    ready = _wait_for_readiness(
        pending,
        probe=probe or generation_ready,
        wait=max(READINESS_WAIT, read_timeout) if wait is None else wait,
        poll=READINESS_POLL if poll is None else poll,
        clock=clock or monotonic,
        pause=pause or sleep,
        logger=logger,
    )
    return len(ready) == len(pending)


def hosts_confirmed_late(apis, responses: dict, *, read_timeout=0, probe=None, wait=None, poll=None, clock=None, pause=None, logger=None) -> list:
    """The hosts whose reload failed only to confirm in time and whose generation became ready afterwards (a job-driven push).

    Per host, because that push keeps each instance's recovery state on its own answer. Only an answer that is the
    confirmation timeout and names its generation is asked about: a refused configuration, a host that did not answer and a
    host that never attempted its reload are not, and are not in the result. The same probe, wait and deadline as
    `generations_became_ready`.
    """
    pending = {}
    for api in apis:
        answer = responses.get(host_of(api))
        if not isinstance(answer, dict) or answer.get("status") == "success" or not is_unconfirmed_reply(answer.get("msg")):
            continue
        if answer.get("generation"):
            pending[api] = answer["generation"]
    if not pending:
        return []
    ready = _wait_for_readiness(
        pending,
        probe=probe or generation_ready,
        wait=max(READINESS_WAIT, read_timeout) if wait is None else wait,
        poll=READINESS_POLL if poll is None else poll,
        clock=clock or monotonic,
        pause=pause or sleep,
        logger=logger,
    )
    return [host_of(api) for api in apis if api in ready]
