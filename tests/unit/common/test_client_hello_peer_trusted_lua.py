"""``hello.peer_trusted`` for ClientHello plugins (port of dev ``5e601654d``).

``hello.ip`` is the PROXY-header address when nginx's realip would swap it in, and ``hello.trusted`` is the configured
network list. Neither tells a plugin whether the *socket peer* matched that list: when the PROXY header carries the same
address as the peer, a trusted and an untrusted peer produce identical ``hello`` tables. ``hello.peer_trusted`` is that
CIDR match. ``tlsdrop.proxy_protocol_client_ip`` keeps its single return value.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ban_lease_lua import needs_lua  # noqa: E402
from test_client_hello_hook_lua import run_hello  # noqa: E402


@needs_lua
def test_the_hello_table_of_a_plain_connection_has_no_trusted_peer():
    run_hello(r"""
plugin("p1")
tlsdrop.register_client_hello_plugins({ "p1" })
tlsdrop.hook("www", false, false, nil)
assert(calls[1].hello.peer_trusted == false, tostring(calls[1].hello.peer_trusted))
""")


@needs_lua
def test_peer_trust_comes_from_the_socket_peer_even_when_the_advertised_address_is_identical():
    run_hello(r"""
plugin("alpha")
tlsdrop.register_client_hello_plugins({ "alpha" })
client.addr = "\1\2\3\4"
client.pp = "1.2.3.4"
for _, networks in ipairs({ "1.2.3.0/24", "192.0.2.0/24" }) do
    tlsdrop.hook("www", true, true, networks)
end
assert(calls[1].hello.ip == calls[2].hello.ip and calls[1].hello.ip == "1.2.3.4")
assert(calls[1].hello.peer_trusted == true and calls[2].hello.peer_trusted == false)
assert(select("#", tlsdrop.proxy_protocol_client_ip("1.2.3.4", "1.2.3.0/24")) == 1)
client.pp = nil
tlsdrop.hook("www", true, true, "1.2.3.0/24")
assert(calls[3].hello.ip == "1.2.3.4" and calls[3].hello.peer_trusted == true)
""")
