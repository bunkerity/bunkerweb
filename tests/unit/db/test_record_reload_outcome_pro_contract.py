"""PRO retro-compatibility pin: what PRO 0.80 `easy_resolve` reads from `bw_metadata`.

PRO reads `failover` (a reload failed and is unresolved) and `failover_message` (an opaque string it searches for the
names of its own config files, `any(name in message ...)`). It reads the two columns directly, never the stored format.
The per-instance map written by `Database.record_reload_outcome` must keep both contracts: `failover` is true exactly
while something is unresolved, and a config name present in the nginx text is a substring of `failover_message`, also
for a multi-line answer stored with its two-space continuation indent.
"""

import pytest

NGINX_TEXT = (
    'config check failed: nginx: [emerg] unknown directive "bogus" in /etc/nginx/easy-resolve-blocklist.conf:3\n'
    "nginx: configuration file /etc/nginx/nginx.conf test failed"
)


@pytest.fixture
def mdb(db):
    db.initialize_db("1.6.19", "Docker")
    return db


def test_a_failing_state_is_a_raised_flag_and_a_message_that_contains_the_config_name(mdb):
    assert mdb.record_reload_outcome({"bw-1": NGINX_TEXT, "(scheduler)": "retrying\nbw-1:5000 - busy"}, fleet=True) == ""
    metadata = mdb.get_metadata()
    assert metadata["failover"] is True
    message = metadata["failover_message"]
    assert isinstance(message, str)
    assert "easy-resolve-blocklist.conf" in message
    assert "/etc/nginx/easy-resolve-blocklist.conf:3" in message  # the indent never splits a name


def test_a_clean_state_is_a_cleared_flag_and_an_empty_message(mdb):
    mdb.record_reload_outcome({"bw-1": NGINX_TEXT})
    mdb.record_reload_outcome({"bw-1": None, "(scheduler)": None}, fleet=True)
    metadata = mdb.get_metadata()
    assert metadata["failover"] is False
    assert metadata["failover_message"] == ""


def test_the_flag_stays_raised_while_any_instance_is_unresolved(mdb):
    mdb.record_reload_outcome({"bw-1": NGINX_TEXT, "bw-2": "other refusal"})
    mdb.record_reload_outcome({"bw-1": None})
    metadata = mdb.get_metadata()
    assert metadata["failover"] is True
    assert "other refusal" in metadata["failover_message"]
    assert "easy-resolve-blocklist" not in metadata["failover_message"]
