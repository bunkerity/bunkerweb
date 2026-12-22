"""`RELOAD_MIN_TIMEOUT` travels with a dispatch like the two yes/no settings, and sizes the reload's read timeout in the worker.

The documentation puts it on the scheduler container. On 1.6 the scheduler used it for every `/reload`:
`max(15, RELOAD_MIN_TIMEOUT, 3 * services)` seconds (`ApiCaller.MIN_RELOAD_TIMEOUT` is 15). On 1.7 the reloads are made by the worker with a
fixed `(5, 30)`, so the setting had no reader. `job_env` carries it as a bounded duration, and `reload_timeout` is the one place that turns
it and the service count into the read timeout.
"""

import pytest

from job_env import FORWARDED_JOB_ENV, accepted_job_env, forwarded_job_env  # type: ignore

NAME = "RELOAD_MIN_TIMEOUT"


class TestTheForwardedDuration:
    def test_it_is_on_the_list(self):
        assert NAME in FORWARDED_JOB_ENV

    @pytest.mark.parametrize(
        "value, expected",
        [("45", "45"), (" 45 ", "45"), ("120", "120"), ("2m", "120"), ("90s", "90"), ("1", "1"), ("30.9", "30")],
    )
    def test_a_duration_is_normalized_to_whole_seconds(self, value, expected):
        assert accepted_job_env({NAME: value}) == {NAME: expected}

    @pytest.mark.parametrize("value", ["121", "9999", "1h", "9" * 30])
    def test_a_longer_wait_is_capped_not_dropped(self, value):
        """An operator who asked for more still gets the longest wait the worker's lease can cover."""
        assert accepted_job_env({NAME: value}) == {NAME: "120"}

    @pytest.mark.parametrize("value", ["", "  ", "0", "-5", "abc", "30 seconds", "1e2x", "inf", "nan", "9" * 300, "x" * 5000, None, 30, 30.5, True, ["30"]])
    def test_anything_else_is_dropped(self, value):
        assert accepted_job_env({NAME: value}) == {}

    def test_the_cap_is_reported_once_at_the_hop_that_applies_it(self):
        warnings = []
        logger = type("L", (), {"warning": staticmethod(warnings.append)})

        assert accepted_job_env({NAME: "9999"}, logger) == {NAME: "120"}
        assert len(warnings) == 1 and NAME in warnings[0] and "120" in warnings[0]
        warnings.clear()
        assert accepted_job_env({NAME: "120"}, logger) == {NAME: "120"}
        assert warnings == []

    def test_the_scheduler_side_reads_it_from_its_environment(self):
        assert forwarded_job_env({NAME: "2m", "DATABASE_URI": "x"}) == {NAME: "120"}
        assert forwarded_job_env({NAME: ""}) == {}


class TestTheReadTimeout:
    @pytest.fixture
    def reload_timeout(self):
        from job_env import reload_timeout  # type: ignore

        return reload_timeout

    @pytest.mark.parametrize(
        "services, setting, expected",
        [
            # unset: today's 30 s, growing with the fleet like 1.6's 3 s per service (1.6 did not cap it; a 120 s read is what a lease can cover)
            (0, None, 30),
            (1, None, 30),
            (10, None, 30),
            (11, None, 33),
            (20, None, 60),
            (100, None, 120),
            (1000, None, 120),
            # set: the larger of the setting and the derived value, never below 30
            (1, "120", 120),
            (20, "120", 120),
            (100, "120", 120),
            (20, "45", 60),
            (1, "45", 45),
            (1, "5", 30),
            (1, "2m", 120),
            (1, "9999", 120),
            # an unusable value is as good as none
            (20, "abc", 60),
            (1, "0", 30),
        ],
    )
    def test_the_read_budget(self, reload_timeout, services, setting, expected):
        environ = {} if setting is None else {NAME: setting}

        assert reload_timeout(services, environ) == (5, expected)

    def test_the_connect_budget_is_the_floors(self, reload_timeout):
        assert reload_timeout(1, {NAME: "120"}, floor=(7, 30)) == (7, 120)

    def test_the_floor_is_what_the_caller_declares(self, reload_timeout):
        assert reload_timeout(1, {}, floor=(5, 40)) == (5, 40)
        assert reload_timeout(1, {NAME: "35"}, floor=(5, 40)) == (5, 40)
