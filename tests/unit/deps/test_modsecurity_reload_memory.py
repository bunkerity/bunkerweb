"""A reload must not copy the ModSecurity rules into the NGINX workers (vendored connector patch)."""

from pathlib import Path

NGINX_SRC = Path(__file__).resolve().parents[3] / "src/deps/src/modsecurity-nginx/src"


def test_a_reload_does_not_copy_the_rules_into_the_workers():
    """An exiting worker must not free the rules it shares with the master, and the master gives freed rules back to the kernel before it forks."""
    module = (NGINX_SRC / "ngx_http_modsecurity_module.c").read_text()
    bodies = {name: module.split(f"ngx_http_modsecurity_cleanup_{name}(void *data)\n{{")[1].split("\n}")[0] for name in ("rules", "instance")}
    assert bodies["rules"].index("ngx_process == NGX_PROCESS_WORKER") < bodies["rules"].index("return;") < bodies["rules"].index("msc_rules_cleanup")
    assert bodies["instance"].index("msc_cleanup") < bodies["instance"].index("ngx_process != NGX_PROCESS_WORKER") < bodies["instance"].index("malloc_trim(0)")
    # glibc has not sorted the freed chunks yet: left to the workers, each of them copies one page per chunk.
    assert bodies["instance"].index("malloc_trim(0)") < bodies["instance"].index("malloc(4096)") < bodies["instance"].index("free(chunk)")
