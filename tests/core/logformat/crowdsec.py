#!/usr/bin/env python3
"""The default access line through CrowdSec: parsed fields, and the Basic-name burst (Docker).

``python3 tests/core/logformat/crowdsec.py explain``
    Sends its own requests, reads its own default lines and passes each one to
    ``cscli explain --type bunkerweb``. The assertion is on the parsed fields, not on ``s01-parse`` alone: a
    line can parse "green" with the request id as the source address. Expected ``source_ip``,
    ``remote_user`` and ``http_status`` come from the request that was sent.

``python3 tests/core/logformat/crowdsec.py burst <hostile|normal> <decision|none>``
    30 requests to missing paths with a Basic name (``hostile``: a name with a space, ``normal``: one that
    fits), then waits for the Local API. ``decision`` expects a decision for the sending address, ``none``
    expects none. Decisions are removed at the end.

Environment: ``BW_TESTS_CONTAINER`` (``bunkerweb``), ``BW_TESTS_CS_CONTAINER`` (``crowdsec``),
``BW_TESTS_CS_LOG`` (the file CrowdSec acquires, read from inside the CrowdSec container: ``bunkerweb.log``, where
the harness's syslog driver writes the container's output, so the default access line, in the default format),
``BW_TESTS_HTTP_PORT`` (``80``), ``BW_TESTS_HTTP_HOST`` (``127.0.0.1``), ``BW_TESTS_CS_HOST`` (``www.example.com``).
"""

import base64
import http.client
import json
import os
import re
import subprocess
import sys
import time

BW = os.environ.get("BW_TESTS_CONTAINER", "bunkerweb")
CS = os.environ.get("BW_TESTS_CS_CONTAINER", "crowdsec")
LOG = os.environ.get("BW_TESTS_CS_LOG", "/var/log/bunkerweb/bunkerweb.log")
PORT = int(os.environ.get("BW_TESTS_HTTP_PORT", "80"))
ADDRESS = os.environ.get("BW_TESTS_HTTP_HOST", "127.0.0.1")
HOST = os.environ.get("BW_TESTS_CS_HOST", "www.example.com")
AGENT = "Mozilla/5.0 (X11; Linux x86_64) Test Agent/1.0 (+spaces here)"
LINE = re.compile(
    r'^(?P<host>\S+) (?P<addr>\S+) - (?P<rid>[0-9a-f]{32}) (?P<slot>\S+) \[[^\]]+\] "GET (?P<path>\S+) HTTP/1\.1" (?P<status>\d{3}) \d+ "-" "(?P<agent>.*)"$'
)
FAILURES = []


def run(*command, stdin=None):
    result = subprocess.run(command, capture_output=True, input=stdin, check=False)
    return result.stdout.decode("utf-8", "replace") + result.stderr.decode("utf-8", "replace")


def read_log():
    """The lines CrowdSec sees: the acquired file, read where CrowdSec mounts it."""
    return run("docker", "exec", CS, "cat", LOG).splitlines()


def get(path, basic=None, agent=AGENT):
    headers = {"Host": HOST, "User-Agent": agent}
    if basic is not None:
        headers["Authorization"] = "Basic " + base64.b64encode(basic).decode()
    connection = http.client.HTTPConnection(ADDRESS, PORT, timeout=10)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


def line_for(path):
    for _ in range(40):
        for line in read_log():
            match = LINE.match(line)
            if match and match["path"] == path:
                return line, match
        time.sleep(0.5)
    return None, None


def sender_address(paths):
    """The client address behind any request whose path matches the pattern, from its default line, whatever the user
    slot holds (a line the parser would reject must still tell us who sent it, or "no decision" proves nothing)."""
    for _ in range(40):
        for line in read_log():
            # Anchored on the access line's own head (host, address, `-`, request id): bunkerweb.log also holds
            # other log lines that quote the request.
            found = re.match(rf'^\S+ (?P<addr>\S+) - [0-9a-f]{{32}} .*"GET {paths} HTTP/1\.1"', line)
            if found:
                return found["addr"]
        time.sleep(0.5)
    return None


def explain(line):
    out = run("docker", "exec", CS, "cscli", "explain", "--log", line, "--type", "bunkerweb", "-v")
    fields = {}
    for key in ("source_ip", "http_status", "http_path"):
        found = re.search(rf"evt\.Meta\.{key}\s*:\s*(\S+)", out)
        fields[key] = found.group(1) if found else None
    found = re.search(r"evt\.Parsed\.remote_user\s*:\s*(.*)", out)
    fields["remote_user"] = found.group(1).strip() if found else None
    fields["s01"] = bool(re.search(r"s01-parse[\s\S]*?(bunkerweb-logs|nginx-logs)", out))
    return fields, out


def cases():
    # www.example.com has no login plugin: whatever name the client claims, the slot is `-`.
    return [
        ("alice", b"alice:pw", "-"),
        ("name with a space", b"a b:pw", "-"),
        ("name with a pipe", b"a|b:pw", "-"),
        ("300 characters", b"x" * 300 + b":pw", "-"),
        ("non-ASCII", "é".encode() + b":pw", "-"),
        ("no Basic header", None, "-"),
    ]


def do_explain():
    for number, (label, basic, slot) in enumerate(cases(), 1):
        path = f"/cs-explain-{number}"
        status = get(path, basic)
        line, match = line_for(path)
        problems = []
        if not match:
            problems.append("no default line found")
        else:
            fields, _ = explain(line)
            expected = {"source_ip": match["addr"], "remote_user": slot, "http_status": str(status)}
            if not fields["s01"]:
                problems.append("not parsed at s01-parse")
            for key, value in expected.items():
                if fields[key] != value:
                    problems.append(f"{key}={fields[key]!r} != {value!r}")
        print(f"{'ok  ' if not problems else 'FAIL'} explain {label:<20} {'; '.join(problems)}", flush=True)
        if problems:
            FAILURES.append(label)
            print("      line:", line)
    return not FAILURES


def decisions():
    out = run("docker", "exec", CS, "cscli", "decisions", "list", "-o", "json")
    try:
        return {item["value"] for entry in (json.loads(out) or []) for item in entry.get("decisions", [])}
    except ValueError:
        return set()


def do_burst(kind, expect):
    name = b"mallory smith" if kind == "hostile" else b"mallory"
    run("docker", "exec", CS, "cscli", "decisions", "delete", "--all")
    for number in range(1, 31):
        get(f"/cs-burst-{kind}-{number}", basic=name + b":pw")
        # Give UDP syslog time to drain. All 30 pauses fit inside http-probing's 10 s leak interval.
        time.sleep(0.25)
    # Any line of the burst: the syslog transport can delay or drop one while CrowdSec still has enough to ban
    address = sender_address(rf"/cs-burst-{kind}-\d+")
    found = False
    for _ in range(30):
        if address in decisions():
            found = True
            break
        time.sleep(2)
        if expect == "none" and _ >= 12:
            break
    run("docker", "exec", CS, "cscli", "decisions", "delete", "--all")
    ok = address is not None and found == (expect == "decision")
    print(f"{'ok  ' if ok else 'FAIL'} burst {kind}: address {address} decision={found}, expected {expect}", flush=True)
    return ok


def main():
    mode = sys.argv[1]
    if mode == "explain":
        ok = do_explain()
    elif mode == "burst":
        ok = do_burst(sys.argv[2], sys.argv[3])
    else:
        sys.exit(f"unknown mode {mode}")
    print(f"LOGFORMAT_CROWDSEC_{mode.upper()}_{'OK' if ok else 'FAILED'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
