"""The "reload needed" flag lives until a round claims it.

It had the lock's 300 s TTL but nothing renewed it. A round whose send, reload and readiness wait ran longer found it gone, released
the lock clean, and the files of the job that raised it stayed on this worker.
"""

from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_reload_broadcast import _LockRedis, _apis, _with_redis

LOCK, DIRTY = TASKS.RELOAD_LOCK_KEY, TASKS.RELOAD_DIRTY_KEY


class _ExpiringRedis(_LockRedis):
    """`_LockRedis` with the TTLs honoured against a clock the test moves."""

    def __init__(self):
        super().__init__()
        self.now = 0
        self.deadlines = {}

    def set(self, key, value, nx=False, ex=None):
        done = super().set(key, value, nx=nx, ex=ex)
        if done:
            self.deadlines.pop(key, None)
            if ex is not None:
                self.deadlines[key] = self.now + ex
        return done

    def eval(self, script, numkeys, *args):
        done = super().eval(script, numkeys, *args)
        if done and script == TASKS.EXTEND_IF_OWNER:
            self.deadlines[args[0]] = self.now + args[2]
        return done

    def advance(self, seconds, holder_alive=True):
        """One beat at a time; a live holder renews its lock at each, nothing renews any other key."""
        while seconds > 0:
            step = min(seconds, TASKS.RELOAD_LOCK_RENEW_EVERY)
            seconds -= step
            self.now += step
            for key, deadline in list(self.deadlines.items()):
                if deadline <= self.now:
                    self.keys.pop(key, None)
                    del self.deadlines[key]
            if holder_alive and LOCK in self.keys:
                self.eval(TASKS.EXTEND_IF_OWNER, 1, LOCK, self.keys[LOCK], TASKS.RELOAD_LOCK_TTL)


def test_a_flag_raised_during_a_long_round_still_gets_its_push():
    client = _ExpiringRedis()
    apis = _apis()
    reload_ok = apis.send_to_apis.return_value

    def reload(*_args, **_kwargs):
        if apis.send_to_apis.call_count == 1:
            TASKS._request_reload_debounced(_apis(), BROKER, LOGGER)  # a second job ends after the archive was built: it loses the lock
            client.advance(TASKS.RELOAD_LOCK_TTL + 1)
        return reload_ok

    apis.send_to_apis.side_effect = reload
    with _with_redis(client):
        TASKS._request_reload_debounced(apis, BROKER, LOGGER)

    assert apis.send_files.call_count == 2, "the second job's files were never sent"
    assert DIRTY not in client.keys and LOCK not in client.keys


def test_a_flag_left_by_a_dead_holder_is_carried_by_the_next_run_once():
    client = _ExpiringRedis()
    client.set(LOCK, "dead-holder", ex=TASKS.RELOAD_LOCK_TTL)
    with _with_redis(client):
        TASKS._request_reload_debounced(_apis(), BROKER, LOGGER)  # loses the lock to a holder that is gone
        assert not TASKS._reload_is_owed(BROKER, LOGGER), "the lock still stands: its holder may be alive"
        client.advance(TASKS.RELOAD_LOCK_TTL, holder_alive=False)
        assert TASKS._reload_is_owed(BROKER, LOGGER)
        TASKS._request_reload_debounced(_apis(), BROKER, LOGGER)
        assert not TASKS._reload_is_owed(BROKER, LOGGER), "one round honours it"
