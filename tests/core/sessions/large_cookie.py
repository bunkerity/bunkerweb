"""Read a compressed antibot session through the packaged nginx worker (#4237)."""

import sys
from base64 import urlsafe_b64decode
from urllib.parse import urlsplit

import httpx

origin = sys.argv[1]
original = "/?session_probe=" + "abcdefgh" * 256
with httpx.Client(base_url=origin, headers={"Host": "www.example.com"}, trust_env=False) as client:
    first = client.get(original)
    assert first.status_code == 302, first.status_code
    cookie = first.cookies["test"]
    # The first three header bytes encode type and little-endian flags.
    flags = int.from_bytes(urlsafe_b64decode(cookie[:4])[1:3], "little")
    assert flags & 0x10, "session was saved without deflate"
    assert not flags & 0x01, "session used server-side storage"

    # Drop the redirect's next hint: only a successfully inflated cookie carries the query.
    challenge = urlsplit(first.headers["location"]).path
    second = client.get(challenge)
    assert second.status_code == 302, second.status_code
    restored = urlsplit(second.headers["location"])
    assert restored.path + "?" + restored.query == original, "original session payload was lost"
    print(f"Recovered {len(original)} bytes from compressed session cookie")
