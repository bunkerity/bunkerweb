#!/usr/bin/env python3
"""The `push-configs` lease on the job broker: short, renewed while its holder runs, and released by the holder's own token only.

A push releases its lease in a `finally`, which a SIGKILL never reaches. The expiry is therefore short, so a dead holder frees it
in about a minute, and a live one renews it from a thread for as long as it needs. A push that cannot show the lease is still its
own stops publishing (`verify`).
"""

from os import getpid
from threading import Event, Thread
from time import monotonic, sleep
from uuid import uuid4

# Compare and act in one step on the broker: each does nothing unless the key still holds the token it is given.
RENEW_LEASE = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
return redis.call('pexpire', KEYS[1], ARGV[2])
"""
RELEASE_LEASE = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
return redis.call('del', KEYS[1])
"""
TAKE_OVER_LEASE = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('set', KEYS[1], ARGV[2], 'PX', ARGV[3])
return 1
"""


class PushLeaseLost(RuntimeError):
    """The push cannot show that the lease is still its own: it sends and reloads nothing more."""


class PushLease:
    """One run's hold of the lease. The value is `<owner>/<nonce>`: the owner says whose dispatch it is, the nonce which process of it."""

    def __init__(self, client, key: str, owner: str, ttl: float, logger):
        self.client = client
        self.key = key
        self.owner = owner
        self.ttl = ttl  # seconds
        self.logger = logger
        self.token = f"{owner}/{uuid4().hex}"
        self.lost = Event()
        self._stop = Event()
        self._pid = getpid()
        self._confirmed = 0.0  # when the last request that the broker answered "yours" was sent

    def acquire(self, reclaimable: bool) -> bool:
        """Take the lease and start renewing it. False when another run holds it and goes on renewing it.

        `reclaimable` takes over at once a lease left by this same dispatch (`owner` is the Celery task id, the same on a
        redelivery). Any other held lease is waited for: one more than its expiry is enough for a dead holder's to run out,
        and a skip would leave the change unapplied until something dispatched another push.
        """
        if not self._take():
            deadline = monotonic() + self.ttl * 1.1
            waiting = False
            while True:
                try:
                    if (reclaimable and self._take_over()) or self._take():
                        break
                except Exception as exc:
                    # The broker answered a moment ago that the lease is held: silence now is no reason to push beside its holder.
                    self.logger.warning(f"Could not ask for the push-configs lease again: {exc}")
                if monotonic() >= deadline:
                    return False
                if not waiting:
                    waiting = True
                    self.logger.warning(f"Another push-configs run holds the lease; waiting up to {self.ttl * 1.1:.0f}s for it to be released or to expire")
                sleep(self.ttl / 30)
        Thread(target=self._beat, daemon=True, name="bw-push-lease").start()
        return True

    def _milliseconds(self) -> int:
        return int(self.ttl * 1000)

    def _take(self) -> bool:
        sent = monotonic()
        if not self.client.set(self.key, self.token, nx=True, px=self._milliseconds()):
            return False
        self._confirmed = sent
        return True

    def _take_over(self) -> bool:
        holder = self.client.get(self.key)
        if holder is None:
            return False
        holder = holder.decode("utf-8", "replace") if isinstance(holder, bytes) else holder
        sent = monotonic()
        if holder.rpartition("/")[0] != self.owner or not self.client.eval(TAKE_OVER_LEASE, 1, self.key, holder, self.token, self._milliseconds()):
            return False
        self.logger.warning("Reclaiming the lease left behind by an interrupted delivery of this same run")
        self._confirmed = sent
        return True

    def _renew(self) -> bool:
        """False once the broker says the key is not this run's. Raises when the broker does not answer."""
        sent = monotonic()
        if int(self.client.eval(RENEW_LEASE, 1, self.key, self.token, self._milliseconds())) != 1:
            self.lost.set()
            return False
        self._confirmed = sent
        return True

    def _beat(self) -> None:
        # Four beats per expiry: three can go unanswered before the key runs out under a push that is still working.
        while not self._stop.wait(self.ttl / 4):
            try:
                if not self._renew():
                    if not self._stop.is_set():
                        self.logger.error("The push-configs lease is no longer held by this run; it will not send anything more")
                    return
            except Exception as exc:
                self.logger.warning(f"Could not renew the push-configs lease ({exc}); trying again")

    def verify(self) -> None:
        """Return when the lease is this run's (renewed on the way), raise `PushLeaseLost` otherwise.

        A lost lease is never taken again, even when the key is free: another push may have run and ended meanwhile, and this
        one holds an older configuration. A broker that does not answer is tolerated only while the key cannot have expired.
        """
        if not self.lost.is_set():
            try:
                if self._renew():
                    return
            except Exception as exc:
                if monotonic() - self._confirmed < self.ttl:
                    self.logger.warning(f"Could not check the push-configs lease ({exc}); it has not expired yet, going on")
                    return
                self.lost.set()
        raise PushLeaseLost("this run no longer holds the push-configs lease: it expired, was taken by another run or went with the broker")

    def release(self) -> None:
        """Stop renewing and delete the key, only if it still holds this run's token. Never raises."""
        if getpid() != self._pid:
            return  # a forked child holds a copy of the token, not the lease
        self._stop.set()
        try:
            self.client.eval(RELEASE_LEASE, 1, self.key, self.token)
        except Exception as exc:
            self.logger.warning(f"Could not release the push-configs lease ({exc}); it expires on its own within {self.ttl:.0f}s")
