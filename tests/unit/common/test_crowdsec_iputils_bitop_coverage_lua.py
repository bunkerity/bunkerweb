"""iputils under real LuaJIT: its `bit` module and FFI/libc are not stubbed.

Set BW_LUAJIT when LuaJIT is outside PATH, as in test_ipv6_ipmatcher_luajit.py.
Decimal IPv6 words follow iputils' exported representation. `bit` returns signed int32 where the vendored
bitop returned unsigned values: the range keys written to the shared dict must stay unsigned.
"""

import ipaddress
import os
import shutil
import subprocess

import pytest
from _lua_state_helpers import CORE, to_lua  # type: ignore

LIB = CORE / "crowdsec" / "lib" / "plugins" / "crowdsec"
LUAJIT = os.environ.get("BW_LUAJIT") or shutil.which("luajit")
needs_jit = pytest.mark.skipif(not LUAJIT, reason="iputils needs real LuaJIT FFI (BW_LUAJIT)")


def run(body):
    script = f'package.path = {to_lua(str(CORE / "?.lua") + ";")} .. package.path\n'
    script += f'local ip = dofile({to_lua(str(LIB / "iputils.lua"))})\n'
    script += body + '\nprint("OK")\n'
    result = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().endswith("OK")


@needs_jit
@pytest.mark.parametrize("address", ["0.0.0.0", "192.0.2.255", "255.255.255.255"])
def test_ipv4_parsing_and_integer_conversion(address):
    value = int(ipaddress.IPv4Address(address))
    run(
        f"""
assert(parseIP4Address({to_lua(address)}) == {value})
local value, v4 = ip.parseIPAddress({to_lua(address)})
assert(value == {value} and v4 == true)
assert(ip.ipToInt({to_lua(address)}) == {value})
""",
    )


@needs_jit
@pytest.mark.parametrize("address", ["", "garbage", "1.2.3", "256.1.2.3", "1.2.3.999", "2001:db8:::1"])
def test_invalid_addresses_return_nil(address):
    run(
        f"""
assert(parseIP4Address({to_lua(address)}) == nil)
local value, v4 = ip.parseIPAddress({to_lua(address)})
assert(value == nil and v4 == false)
""",
    )


@needs_jit
@pytest.mark.parametrize(
    "address",
    ["::", "::1", "2001:db8::1234", "ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff", "::ffff:c000:201", "2001:db8::192.0.2.1", "64:ff9b::192.0.2.1"],
)
def test_ipv6_parsing_preserves_all_network_order_words(address):
    value = int(ipaddress.IPv6Address(address))
    words = [(value >> (32 * i)) & 0xFFFFFFFF for i in range(4)]
    run(
        f"""
local value, v4 = ip.parseIPAddress({to_lua(address)})
assert(value ~= nil and v4 == false)
for i, expected in ipairs({to_lua(words)}) do assert(tonumber(value.uint32[i-1]) == expected) end
""",
    )


@needs_jit
def test_ipv6_concatenation_table_merge_and_no_endian_globals():
    run(
        """
assert(bswap == nil and hton == nil and ntoh == nil and bswap16 == nil)
assert(ip.concatIPv6({0, 0, 0, 1}) == 1)
assert(ip.concatIPv6({1, 0, 0, 0}) == 2^96)
assert(ip.concatIPv6({1, 2}) == nil and ip.concatIPv6('bad') == nil)
assert(ip.ipToInt(nil) == 0 and ip.ipToInt(123) == 0)
local empty = mergeTables(); assert(next(empty) == nil)
local first = {keep=1, override=2}
local merged = mergeTables(first, {override=3}, {last=4})
assert(merged == first and merged.keep == 1 and merged.override == 3 and merged.last == 4)
""",
    )


@needs_jit
@pytest.mark.parametrize("version", [4, 6])
def test_every_cidr_mask_and_membership_boundary(version):
    bits = 32 if version == 4 else 128
    # Python ipaddress supplies independent masks and addresses at either side of each prefix.
    cases = []
    for prefix in range(bits + 1):
        network = ipaddress.ip_network(f"{'192.0.2.129' if version == 4 else '2001:db8:1234:5678:9abc:def0:1234:5678'}/{prefix}", strict=False)
        mask = int(network.netmask)
        base = int(network.network_address)
        last = int(network.broadcast_address)
        if version == 4:
            cases.append(f"assert(ip.cidrToInt({prefix}, 'ipv4') == '{mask}')")
            for address, expected in [(base, base), (last, base)]:
                cases.append(f"assert(ip.ipv4_band({address}, {mask}) == {expected})")
            if last < (1 << bits) - 1:
                cases.append(f"assert(ip.ipv4_band({last + 1}, {mask}) ~= {base})")
        else:
            words = [(mask >> shift) & 0xFFFFFFFF for shift in (96, 64, 32, 0)]
            base_words = ":".join(str((base >> shift) & 0xFFFFFFFF) for shift in (96, 64, 32, 0))
            cases.append(f"assert(ip.cidrToInt({prefix}, 'ipv6') == {to_lua(':'.join(map(str, words)))})")
            for address, equal in [(base, True), (last, True)] + ([(last + 1, False)] if last < (1 << bits) - 1 else []):
                address_words = ":".join(str((address >> shift) & 0xFFFFFFFF) for shift in (96, 64, 32, 0))
                cases.append(f"assert(ip.ipv6_band({to_lua(address_words)}, {to_lua(words)}) {'==' if equal else '~='} {to_lua(base_words)})")
    run("\n".join(cases))


@needs_jit
def test_split_ranges_and_cidr_type_guard():
    run(
        """
for _, range in ipairs({'192.0.2.1/24', '2001:db8::1/128'}) do
    local addr, prefix = ip.splitRange(range)
    assert(addr .. '/' .. prefix == range)
end
for _, input in ipairs({false, 123, '', '192.0.2.1', '192.0.2.1/no'}) do
    local addr, prefix = ip.splitRange(input); assert(addr == nil and prefix == nil)
end
local addr, prefix = ip.splitRange(nil); assert(addr == nil and prefix == nil)
assert(ip.cidrToInt('bad', {}) == nil)
assert(ip.cidrToInt(1, 'unknown') == nil)
assert(#ip.netmasks_by_key_type.ipv4 == 33 and #ip.netmasks_by_key_type.ipv6 == 129)
""",
    )


@needs_jit
@pytest.mark.parametrize("address", ["prefix192.0.2.1", "192.0.2.1suffix", "-1.2.3.4"])
def test_ipv4_parser_rejects_surrounding_text(address):
    run(f"assert(parseIP4Address({to_lua(address)}) == nil)")


@needs_jit
def test_ipv6_parser_accepts_dotted_mapped_addresses_directly():
    run(
        """
local value = parseIP6Address('::ffff:192.0.2.1')
assert(value ~= nil and tonumber(value.uint32[0]) == 0xc0000201 and tonumber(value.uint32[1]) == 0xffff)
""",
    )


@needs_jit
@pytest.mark.parametrize("address", ["::ffff:192.0.2.1", "::FFFF:192.0.2.1"])
def test_dispatch_preserves_mapped_ipv6_address_family(address):
    # IPv6 policy: mapped addresses share the IPv4 client's decision identity.
    run(f"local value, v4 = ip.parseIPAddress({to_lua(address)}); assert(value == 0xc0000201 and v4 == true)")


def _words(value, count):
    return [(value >> (32 * i)) & 0xFFFFFFFF for i in reversed(range(count))]


@needs_jit
@pytest.mark.parametrize(
    ("address", "prefix"),
    [("200.1.2.3", 16), ("255.255.255.255", 32), ("128.0.0.0", 1), ("192.0.2.129", 25), ("10.1.2.3", 8), ("0.0.0.0", 0)],
)
def test_ipv4_range_key_is_unsigned_for_every_half_of_the_space(address, prefix):
    # Raw LuaJIT bit.band answers a negative int32 from 128.0.0.0 up and would orphan keys written before a reload.
    network = ipaddress.ip_network(f"{address}/{prefix}", strict=False)
    mask, base = int(network.netmask), int(network.network_address)
    run(f"""
local value = parseIP4Address({to_lua(address)})
assert(value == {int(ipaddress.IPv4Address(address))})
local mask = ip.netmasks_by_key_type.ipv4[{32 - prefix + 1}]
assert(mask == {mask} and tostring(ip.cidrToInt({prefix}, 'ipv4')) == '{mask}')
local band = ip.ipv4_band(value, mask)
assert(band == {base} and band >= 0, band)
assert('ipv4_' .. tostring(mask) .. '_' .. tostring(band) == 'ipv4_{mask}_{base}')
-- sync.lua rebuilds the covering keys from the decimal text of a stored key
assert(ip.ipv4_band('{int(ipaddress.IPv4Address(address))}', mask) == {base})
""")


@needs_jit
@pytest.mark.parametrize(
    ("address", "prefix"),
    [("fe80::1234:5678", 64), ("ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff", 128), ("2001:db8:8000::1", 33), ("8000::1", 1), ("::1", 128)],
)
def test_ipv6_range_key_words_are_unsigned(address, prefix):
    network = ipaddress.ip_network(f"{address}/{prefix}", strict=False)
    base_key = ":".join(str(word) for word in _words(int(network.network_address), 4))
    mask_words = _words(int(network.netmask), 4)
    run(f"""
local value = parseIP6Address({to_lua(address)})
assert(value ~= nil)
local text = value.uint32[3] .. ':' .. value.uint32[2] .. ':' .. value.uint32[1] .. ':' .. value.uint32[0]
local mask = ip.netmasks_by_key_type.ipv6[{129 - prefix}]
assert(table.concat(mask, ':') == {to_lua(':'.join(map(str, mask_words)))})
assert(ip.ipv6_band(text, mask) == {to_lua(base_key)})
""")
