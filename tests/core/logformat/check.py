#!/usr/bin/env python3
"""Live checks of the user slot of the default access log (Docker).

``python3 tests/core/logformat/check.py <logformat|authbasic>``

Two logs run next to each other on the same requests:

* ``ACCESS_LOG_1`` prints ``$request_id`` and the raw variables, each between brackets:
  ``au=[$auth_user] bau=[$bw_auth_user] ru=[$remote_user]``, so every assertion can tell the identity a
  plugin wrote and the identity core kept from the client's Basic name;
* ``ACCESS_LOG_2`` has no format of its own and inherits the default one, the line under test.

Every request carries its own user agent (it holds spaces on purpose). The default line is matched whole
against an exact pattern built from what is known: host, client address, request, status, referer and
user agent; only the request id comes from the raw line. Each "survives" case has a contrasting request
on the same service without the header, which must print ``-``.

The static fixtures of ``www/`` are provisioned by ``tests/scripts/before/logformat.sh``: the web root belongs to
33:101 and the runner cannot write there.

Environment: ``BW_TESTS_CONTAINER`` (``bunkerweb``), ``BW_TESTS_HTTP_PORT`` (``80``),
``BW_TESTS_HTTP_HOST`` (``127.0.0.1``).
"""

import base64
import http.client
import os
import re
import subprocess
import sys
import time
from pathlib import Path

CONTAINER = os.environ.get("BW_TESTS_CONTAINER", "bunkerweb")
PORT = int(os.environ.get("BW_TESTS_HTTP_PORT", "80"))
ADDRESS = os.environ.get("BW_TESTS_HTTP_HOST", "127.0.0.1")
RAW_LOG = "/var/log/bunkerweb/logformat_raw.log"
DEFAULT_LOG = "/var/log/bunkerweb/logformat_default.log"
HERE = Path(__file__).resolve().parent
# The backend of the proxied hosts is the harness app (tests/misc/api/main.py): it has no `/`, its
# `/accept_methods` answers 200 to GET.
OK_PATH = "/accept_methods"

RAW = re.compile(r"^(?P<host>\S+) (?P<addr>\S+) (?P<rid>[0-9a-f]{32}) au=\[(?P<au>[^\]]*)\] bau=\[(?P<bau>[^\]]*)\] ru=\[(?P<ru>[^\]]*)\]$")
FAILURES = []
COUNTER = [0]
RUN = f"{os.getpid():x}"  # the logs are appended to by every run: a user agent must be unique to its request


def esc(value):
    """What nginx prints for a variable in a default-escaped log: control, quote, backslash and high bytes as \\xHH."""
    data = value.encode("latin-1") if isinstance(value, str) else value
    return "".join(chr(b) if 0x20 <= b < 0x7F and b not in (0x22, 0x5C) else f"\\x{b:02X}" for b in data)


def docker_cat(path):
    result = subprocess.run(["docker", "exec", "-u", "root", CONTAINER, "cat", path], capture_output=True, check=False)
    return result.stdout.decode("utf-8", "surrogateescape").splitlines()


def docker_logs_since(stamp):
    result = subprocess.run(["docker", "logs", "--since", stamp, CONTAINER], capture_output=True, check=False)
    return (result.stdout + result.stderr).decode("utf-8", "replace")


def request(host, path, headers=None, basic=None, agent=None):
    """One GET. Returns (status, user agent used). ``basic`` is the decoded ``name:password`` bytes."""
    COUNTER[0] += 1
    agent = agent or f"Mozilla/5.0 (X11; Linux x86_64) Test Agent/1.0 (+spaces here) c{COUNTER[0]:03d}-{RUN}"
    sent = {"Host": host, "User-Agent": agent}
    sent.update(headers or {})
    if basic is not None:
        sent["Authorization"] = "Basic " + base64.b64encode(basic).decode()
    connection = http.client.HTTPConnection(ADDRESS, PORT, timeout=10)
    try:
        connection.request("GET", path, headers=sent)
        response = connection.getresponse()
        response.read()
        return response.status, agent
    finally:
        connection.close()


def lines_for(agent, tries=20):
    """The raw and the default line of the request that carried ``agent``; the default is the same request id."""
    for _ in range(tries):
        raw_lines = [line for line in docker_cat(RAW_LOG) if line.rstrip().endswith(f" ua=[{agent}]")]
        if len(raw_lines) == 1:
            match = RAW.match(raw_lines[0].rsplit(" ua=[", 1)[0])
            if match:
                default = [line for line in docker_cat(DEFAULT_LOG) if f" {match['rid']} " in line]
                if len(default) == 1:
                    return match, default[0]
        time.sleep(0.5)
    return None, None


def check(label, host, path, expect_slot, expect_status, expect_au=None, expect_bau=None, expect_ru=None, headers=None, basic=None, agent=None):
    status, agent = request(host, path, headers=headers, basic=basic, agent=agent)
    raw, default = lines_for(agent)
    problems = []
    if status != expect_status:
        problems.append(f"status {status} != {expect_status}")
    if raw is None:
        problems.append("no log line found")
    else:
        pattern = (
            rf"^{re.escape(host)} {re.escape(raw['addr'])} - {raw['rid']} (?P<slot>\S+) \[[^\]]+\] "
            rf'"GET {re.escape(path)} HTTP/1\.1" {expect_status} \d+ "-" "{re.escape(agent)}"$'
        )
        match = re.match(pattern, default or "")
        if not match:
            problems.append("default line does not match the exact pattern")
        elif match["slot"] != expect_slot:
            problems.append(f"slot {match['slot']!r} != {expect_slot!r}")
        for key, expected in (("au", expect_au), ("bau", expect_bau), ("ru", expect_ru)):
            if expected is not None and raw[key] != esc(expected):
                problems.append(f"raw {key}=[{raw[key]}] != [{esc(expected)}]")
    verdict = "ok  " if not problems else "FAIL"
    print(f"{verdict} {label:<52} slot={expect_slot!r:<12} {default if problems or os.environ.get('V') else ''} {'; '.join(problems)}", flush=True)
    if problems:
        FAILURES.append(label)
    return default


def names():
    """The table of names, written by the stand-in plugin in the access phase (proxied service, plugin first)."""
    host = "proxy.example.com"
    table = [
        ("alice", "alice"),
        ("a@b.c", "a@b.c"),
        ("a+b", "a+b"),
        ("a%20b", "a%20b"),
        ("a b", "-"),
        ("a|b", "-"),
        ("auth0|123", "-"),
        ("\xe9", "-"),  # one non-ASCII byte
        ("x" * 256, "x" * 256),
        ("x" * 300, "-"),
    ]
    for value, slot in table:
        label = f"server name {value[:24]!r}" + ("..." if len(value) > 24 else "")
        check(label, host, OK_PATH, slot, 200, expect_au=value, expect_bau=value, expect_ru="-", headers={"X-Test-User": value})
    check("server name empty (header sent empty)", host, OK_PATH, "-", 200, expect_au="", expect_bau="", expect_ru="-", headers={"X-Test-User": ""})
    check("no server name, no Basic header", host, OK_PATH, "-", 200, expect_au="", expect_bau="", expect_ru="-")
    # Basic name together with a different valid server name: the server's name wins, the client's text stays in $remote_user.
    check(
        "Basic mallory + server alice",
        host,
        OK_PATH,
        "alice",
        200,
        expect_au="alice",
        expect_bau="alice",
        expect_ru="mallory",
        headers={"X-Test-User": "alice"},
        basic=b"mallory:pw",
    )
    # Basic name together with an invalid server name: `-`, the client does not take the slot.
    check(
        "Basic mallory + server a|b (invalid)",
        host,
        OK_PATH,
        "-",
        200,
        expect_au="a|b",
        expect_bau="a|b",
        expect_ru="mallory",
        headers={"X-Test-User": "a|b"},
        basic=b"mallory:pw",
    )
    check(
        "Basic mallory + server 300 chars",
        host,
        OK_PATH,
        "-",
        200,
        expect_bau="x" * 300,
        expect_ru="mallory",
        headers={"X-Test-User": "x" * 300},
        basic=b"mallory:pw",
    )


def basic_only():
    """No plugin on the service: the client's Basic name, when it fits, else `-`."""
    host = "plain.example.com"
    cases = [
        ("mallory", b"mallory:pw", "mallory", "mallory"),
        ("a@b.c", b"a@b.c:pw", "a@b.c", "a@b.c"),
        ("a b (space)", b"a b:pw", "-", "a b"),
        ("a|b", b"a|b:pw", "-", "a|b"),
        ("300 chars", b"x" * 300 + b":pw", "-", "x" * 300),
        ("non-ASCII", "é".encode() + b":pw", "-", None),
        ("alice + trailing newline", b"alice\n:pw", "-", None),
    ]
    for label, basic, slot, expect_ru in cases:
        check(f"Basic only: {label}", host, OK_PATH, slot, 200, expect_au="", expect_bau="", expect_ru=expect_ru, basic=basic)
    check("Basic only: no header", host, OK_PATH, "-", 200, expect_au="", expect_bau="", expect_ru="-")


def redirects():
    alice = {"X-Test-User": "alice"}
    proxy, static, late = "proxy.example.com", "static.example.com", "late.example.com"
    check("proxied 200", proxy, OK_PATH, "alice", 200, expect_bau="alice", headers=alice)
    check("proxied 200, contrast without header", proxy, OK_PATH, "-", 200, expect_bau="", expect_au="")
    check("proxied 404, a path the backend does not have", proxy, "/not-a-route", "alice", 404, expect_bau="alice", headers=alice)
    check("static index (internal redirect)", static, "/", "alice", 200, expect_bau="alice", expect_au="", headers=alice)
    check("static index, contrast without header", static, "/", "-", 200, expect_bau="", expect_au="")
    check("static plain file", static, "/fb/real.txt", "alice", 200, expect_bau="alice", headers=alice)
    check("try_files $uri /fallback.html", static, "/fb/missing.txt", "alice", 200, expect_bau="alice", expect_au="", headers=alice)
    check("try_files, contrast without header", static, "/fb/missing.txt", "-", 200, expect_bau="", expect_au="")
    check("missing path, BunkerWeb 404 page", static, "/nope", "alice", 404, expect_bau="alice", headers=alice)
    check("missing path 404, contrast without header", static, "/nope", "-", 404, expect_bau="")
    check("try_files ... @named", static, "/named", "alice", 200, expect_bau="alice", headers=alice)
    # Denials. `proxy` runs the stand-in first, so the identity exists when blacklist denies; `late` runs it after.
    check("403, identity written before the denial", proxy, OK_PATH, "alice", 403, expect_bau="alice", headers=alice, agent=f"BadBot a {RUN}")
    check("403, plugin never ran, no Basic", late, OK_PATH, "-", 403, expect_bau="", expect_au="", headers=alice, agent=f"BadBot b {RUN}")
    check(
        "403, plugin never ran, Basic mallory (fallback)",
        late,
        OK_PATH,
        "mallory",
        403,
        expect_bau="",
        expect_ru="mallory",
        headers=alice,
        basic=b"mallory:pw",
        agent=f"BadBot c {RUN}",
    )


def authbasic():
    """Core authbasic through the same two logs. The service, user and password come from the environment."""
    host = os.environ.get("BW_TESTS_AUTHBASIC_HOST", "www.example.com")
    user = os.environ.get("BW_TESTS_AUTHBASIC_USER", "bunkerity")
    password = os.environ.get("BW_TESTS_AUTHBASIC_PASSWORD", "Secr3tP@ssw0rd")
    good = f"{user}:{password}".encode()
    # The assertion that fails if authbasic stops writing $auth_user: the server-owned identity is the checked name.
    check("authbasic good credentials", host, "/", user, 200, expect_au=user, expect_bau=user, expect_ru=user, basic=good)
    static_host = os.environ.get("BW_TESTS_AUTHBASIC_STATIC_HOST")
    if static_host:
        # No server-level set of $auth_user here, so the map variable itself survives the redirect too: only the slot and $bw_auth_user are asserted.
        check("authbasic good credentials, static index", static_host, "/", user, 200, expect_bau=user, expect_ru=user, basic=good)
    # A rejected credential sets nothing: the server-owned identity stays empty, the slot falls back to the attempted name when it fits.
    check("authbasic bad password (attempted name fits)", host, "/", user, 401, expect_au="", expect_bau="", expect_ru=user, basic=f"{user}:wrong".encode())
    check("authbasic unknown user (attempted name fits)", host, "/", "mallory", 401, expect_au="", expect_bau="", expect_ru="mallory", basic=b"mallory:pw")
    check("authbasic attempted name with a space", host, "/", "-", 401, expect_au="", expect_bau="", expect_ru="a b", basic=b"a b:pw")
    check("authbasic attempted name, 300 chars", host, "/", "-", 401, expect_au="", expect_bau="", basic=b"x" * 300 + b":pw")
    # No header: the bracketed log shows $auth_user as [] and $remote_user as [-], the default slot `-`.
    check("authbasic no header", host, "/", "-", 401, expect_au="", expect_bau="", expect_ru="-")
    check("authbasic bad Authorization scheme", host, "/", "-", 401, expect_au="", expect_bau="", expect_ru="-", headers={"Authorization": "Bearer abc"})


def install_plugin():
    """Copy the stand-in plugin where the scheduler loads external plugins; the next stack restart picks it up."""
    scheduler = os.environ.get("BW_TESTS_SCHEDULER", "bw-scheduler")
    subprocess.run(["docker", "exec", "-u", "root", scheduler, "rm", "-rf", "/data/plugins/authuser"], check=True)
    subprocess.run(["docker", "cp", str(HERE / "plugin" / "authuser"), f"{scheduler}:/data/plugins/authuser"], check=True)
    print(f"ok   stand-in plugin copied to {scheduler}:/data/plugins/authuser")


def nginx_t():
    """The rendered tree is accepted, carries the declarations once and none in the stream confs; an undeclared variable is refused."""

    def run_nginx(*args, user="nginx"):
        result = subprocess.run(["docker", "exec", "-u", user, CONTAINER, *args], capture_output=True, check=False)
        return result.returncode, (result.stdout + result.stderr).decode("utf-8", "replace")

    def verdict(label, ok, detail=""):
        print(f"{'ok  ' if ok else 'FAIL'} {label} {detail}", flush=True)
        if not ok:
            FAILURES.append(label)

    code, out = run_nginx("nginx", "-t")
    verdict("nginx -t accepts the rendered tree", code == 0, out.strip().splitlines()[-1] if out.strip() else "")
    code, dump = run_nginx("nginx", "-T")
    verdict("the http level declares $auth_user once, by map", len(re.findall(r'^\s*map "" \$auth_user \{', dump, re.M)) == 1)
    verdict("the http level declares $bw_auth_user once, by map", len(re.findall(r'^\s*map "" \$bw_auth_user \{', dump, re.M)) == 1)
    verdict("no set directive declares $bw_auth_user or $bw_log_user", not re.search(r"^\s*set \$bw_(auth|log)_user\b", dump, re.M))
    pro_style = len(re.findall(r'^\s*set \$auth_user "";', dump, re.M))
    verdict("the released-PRO-shaped server-level set is present next to the map", pro_style >= 1, f"({pro_style} server blocks)")
    _, listing = run_nginx("sh", "-c", "grep -l 'auth_user\\|bw_log_user' /etc/nginx/*stream*.conf /etc/nginx/*/*stream*.conf 2>/dev/null || true")
    verdict("no stream conf mentions the variables", listing.strip() == "", listing.strip())
    # Negative control: the same tree with an undeclared variable in the log format must be refused.
    http_conf = "/etc/nginx/http.conf"
    run_nginx("cp", http_conf, http_conf + ".t1bak")
    try:
        code, _ = run_nginx("sed", "-i", "/^log_format/s/\\$bw_log_user/$bw_not_declared/", http_conf)
        code, out = run_nginx("nginx", "-t")
        verdict(
            "negative control: an undeclared variable is refused",
            code != 0 and "unknown" in out and "bw_not_declared" in out,
            out.strip().splitlines()[0] if out.strip() else "",
        )
    finally:
        run_nginx("mv", http_conf + ".t1bak", http_conf)
    code, out = run_nginx("nginx", "-t")
    verdict("the restored tree is accepted again", code == 0)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "logformat"
    if mode == "install-plugin":
        install_plugin()
        print("LOGFORMAT_INSTALL-PLUGIN_OK")
        return
    if mode == "nginx-t":
        nginx_t()
        print(f"LOGFORMAT_NGINX-T_{'FAILED ' + str(len(FAILURES)) if FAILURES else 'OK'}")
        sys.exit(1 if FAILURES else 0)
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1))
    if mode == "logformat":
        names()
        basic_only()
        redirects()
    elif mode == "authbasic":
        authbasic()
    else:
        sys.exit(f"unknown mode {mode}")
    time.sleep(1)
    noise = [line for line in docker_logs_since(started).splitlines() if re.search(r"uninitialized|not changeable|\[emerg\]", line)]
    if noise:
        FAILURES.append("error log")
        print("FAIL error log holds:", *noise[:5], sep="\n  ")
    else:
        print("ok   error log has no 'uninitialized', 'not changeable' or [emerg] line")
    print(f"LOGFORMAT_{mode.upper()}_{'FAILED ' + str(len(FAILURES)) if FAILURES else 'OK'}")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
