"""A decision deleted in the Local API stops applying at the next stream pull.

The answers below follow what CrowdSec 1.8.1 does: the stream reports one decision per type, scope and value (the
longest) and reports it deleted only when no decision of those three is still active.
"""

import pytest
from _crowdsec_lua_helpers import LUA  # type: ignore

import test_crowdsec_bouncer_stream_coverage_lua as stream  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

# value, an address it covers
TARGETS = [("198.51.100.0/24", "198.51.100.7"), ("200.1.0.0/16", "200.1.2.3"), ("255.255.255.255", "255.255.255.255"), ("2001:db8::/33", "2001:db8::1")]


def run(tmp_path, body, setup=""):
    return stream.run(tmp_path, body, setup=setup)


@pytest.mark.parametrize("value,address", TARGETS)
def test_a_value_deleted_after_its_shorter_decision_was_withheld_is_lifted(tmp_path, value, address):
    scope = "Range" if "/" in value else "Ip"
    # Two decisions on one value: the stream only ever sent the longer one (1). Deleting 1 is not reported while the
    # other is active; deleting the other one (2), which this bouncer never saw, is.
    out = run(
        tmp_path,
        f"""
assert(boot()); stream({{decision(1,'{value}','{scope}','ban','4h')}}); poll()
local before=allowed('{address}')
advance(); stream({{}}, {{decision(2,'{value}','{scope}','ban','-1s')}}); poll()
local after=allowed('{address}')
CACHE.data, CACHE.deadlines = {{}}, {{}}; assert(boot()); RESPONSE={{status=500, body=''}}
emit({{before=before, after=after, restored=allowed('{address}')}})
""",
    )
    assert out["before"]["allowed"] is False
    assert out["after"] == {"allowed": True}
    # nor does the on-disk checkpoint bring it back after a restart with the Local API down
    assert out["restored"]["allowed"] is True


@pytest.mark.parametrize(
    "other,scope",
    [("200.1.2.3/16", "Range"), ("200.1.0.0/24", "Range"), ("200.1.0.7", "Ip")],
    ids=["same network, other value", "narrower range", "address"],
)
def test_a_deletion_leaves_every_other_decision_that_covers_the_address(tmp_path, other, scope):
    out = run(
        tmp_path,
        f"""
assert(boot()); local first=decision(1,'200.1.0.0/16','Range','ban','4h')
stream({{first, decision(2,'{other}','{scope}','ban','4h')}}); poll()
advance(); stream({{}}, {{first}}); poll()
local kept=allowed('200.1.0.7')
advance(); stream({{}}, {{decision(2,'{other}','{scope}','ban','-1s')}}); poll()
emit({{kept=kept, after=allowed('200.1.0.7')}})
""",
    )
    assert out["kept"]["allowed"] is False
    assert out["after"] == {"allowed": True}
