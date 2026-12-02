"""CrowdSec ``csmod.Allow`` buffers the request body only when a captcha solution is pending (dev 52af3802e).

With a captcha provider configured, ``Allow`` used to call ``get_body()`` on every request before it looked at
the captcha state, so every allowed request was buffered (``ngx.req.read_body``) for nothing. The real
``lib/bouncer.lua`` runs under plain ``lua`` through the harness of ``test_crowdsec_challenge_lua``.
"""

from test_crowdsec_challenge_lua import run  # type: ignore

# Harness flags: BOUNCER_SOURCE 1, APPSEC_SOURCE 2, VERIFY_STATE 4, VALIDATED_STATE 8. Allow() drops the
# state of a LAPI decision once the IP is allowed again, so an allowed request keeps only an AppSec one.
PENDING = {"captcha_1.2.3.4": ["/previous", 2 + 4]}
VALIDATED = {"captcha_1.2.3.4": ["/previous", 2 + 8]}
PENDING_LAPI = {"captcha_1.2.3.4": ["/previous", 1 + 4]}

ALLOW_COUNTING_READS = """
local reads = 0
ngx.req.read_body = function() reads = reads + 1 end
local ok, msg = csmod.Allow("1.2.3.4", nil, nil, CHALLENGE_PREFIX)
print("RET=" .. tostring(ok) .. "|" .. tostring(msg))
print("READS=" .. reads)
"""


NO_APPSEC = {"APPSEC_ENABLED": False}


def reads(out: str) -> int:
    return int(next(line for line in out.splitlines() if line.startswith("READS=")).split("=", 1)[1])


def test_an_allowed_request_does_not_buffer_its_body_when_a_captcha_is_configured():
    out = run(ALLOW_COUNTING_READS, captcha_usable=True, conf=NO_APPSEC, request_body="x" * 1024)
    assert "RET=true|allow" in out
    assert reads(out) == 0, "a request with no pending captcha must not be buffered"


def test_a_validated_captcha_does_not_buffer_the_body_either():
    out = run(ALLOW_COUNTING_READS, captcha_usable=True, conf=NO_APPSEC, request_body="x", cache=VALIDATED)
    assert reads(out) == 0


def test_a_pending_captcha_still_reads_the_body_to_verify_the_solution():
    """Control: the guard must not stop the verify step."""
    out = run(ALLOW_COUNTING_READS, captcha_usable=True, conf=NO_APPSEC, request_body="solution", cache=PENDING)
    assert reads(out) == 1


def test_a_pending_lapi_captcha_reads_the_body_too():
    out = run(
        ALLOW_COUNTING_READS, captcha_usable=True, conf=NO_APPSEC, request_body="solution", cache=PENDING_LAPI, allowip_ok=False, allowip_remediation="captcha"
    )
    assert reads(out) == 1
