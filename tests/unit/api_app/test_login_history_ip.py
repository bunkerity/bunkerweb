"""The login history column holds 39 characters; an IPv6 address with a dotted IPv4 tail can be spelled with 45."""

import pytest
from test_biscuit_run_limit import VERSION  # noqa: F401 - import bootstrap

from app.routers.users import LoginRequest


@pytest.mark.parametrize(
    "sent,stored",
    [
        ("0000:0000:0000:0000:0000:ffff:192.168.100.200", "192.168.100.200"),
        ("2001:0DB8:0000:0000:0000:0000:192.168.100.200", "2001:db8::c0a8:64c8"),
        ("203.0.113.7", "203.0.113.7"),
    ],
)
def test_the_login_history_keeps_an_address_longer_than_its_column(sent, stored):
    assert LoginRequest(ip=sent, user_agent="ua").ip == stored


def test_a_value_that_is_no_address_stays_bound_to_the_column():
    assert LoginRequest(ip="unknown", user_agent="ua").ip == "unknown"
    with pytest.raises(ValueError):
        LoginRequest(ip="x" * 40, user_agent="ua")
