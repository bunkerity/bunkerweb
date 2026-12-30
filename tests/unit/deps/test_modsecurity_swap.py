"""The connector can replace its rule sets in a running worker: what keeps that safe must stay in the vendored sources.

The behaviour itself needs a compiled module; these checks are the ones a re-vendor or a later edit can break without a compiler noticing.
"""

from pathlib import Path
import re

DEPS = Path(__file__).resolve().parents[3] / "src/deps"
CONNECTOR = DEPS / "src/modsecurity-nginx/src"
LIBRARY = DEPS / "src/modsecurity"
MODULE = (CONNECTOR / "ngx_http_modsecurity_module.c").read_text()
ACCESS = (CONNECTOR / "ngx_http_modsecurity_access.c").read_text()

# the interface LuaJIT calls through ffi.C
INTERFACE = (
    "int bw_modsec_swap_version(void)",
    "int bw_modsec_stage_begin(const char **err)",
    "int bw_modsec_stage_file(const char *path)",
    "int bw_modsec_stage_pending(void)",
    "int bw_modsec_stage_step(const char **err)",
    "void bw_modsec_stage_commit(void)",
    "void bw_modsec_stage_abort(void)",
    "int bw_modsec_live_sets(void)",
    "int bw_modsec_retired_sets(void)",
)


def body(source, name):
    """The body of the C function `name`."""
    match = re.search(rf"^(?:[\w:]+ )?{re.escape(name)}\([^;{{]*\)(?: const)?\s*\{{\n(.*?)^\}}$", source, re.M | re.S)
    assert match, f"{name}() is gone"
    return match.group(1)


def test_the_module_exports_the_interface_lua_declares():
    header = " ".join((CONNECTOR / "ngx_http_modsecurity_common.h").read_text().split())
    for prototype in INTERFACE:
        result, rest = prototype.split(" ", 1)
        assert f"{prototype};" in header
        assert f"\n{result}\n{rest}\n{{" in MODULE


def test_a_transaction_holds_the_set_it_was_created_with_and_releases_it_once():
    create = body(MODULE, "ngx_http_modsecurity_create_ctx")
    assert "msc_new_transaction(mmcf->modsec, rules," in create and "msc_new_transaction_with_id(mmcf->modsec, rules," in create
    # counted only once the transaction and therefore its cleanup exist
    assert create.index("ctx->modsec_transaction == NULL") < create.index("ctx->set->users++") < create.index("cln->handler = ngx_http_modsecurity_cleanup;")
    cleanup = body(MODULE, "ngx_http_modsecurity_cleanup")
    # the transaction refers to the rules of the set, so it goes first
    assert cleanup.index("msc_transaction_cleanup") < cleanup.index("ngx_http_modsecurity_set_release(ctx->set)") < cleanup.index("ctx->set = NULL")


def test_commit_only_moves_pointers_of_a_complete_stage():
    commit = body(MODULE, "bw_modsec_stage_commit")
    assert commit.index("mmcf->stage != NGX_HTTP_MODSECURITY_STAGE_BUILT") < commit.index("confs[i]->set = confs[i]->staged;")
    for fallible in ("msc_create_rules_set", "msc_rules_add", "msc_rules_merge", "ngx_alloc", "ngx_calloc", "ngx_palloc"):
        assert fallible not in commit
    # a swap must not change which blocks look equal to an internal redirect
    assert "rules_origin" not in MODULE[MODULE.index("Rule swap in a running process") :].split("static ngx_queue_t")[1]


def test_a_build_refuses_what_it_cannot_replay():
    build = body(MODULE, "ngx_http_modsecurity_build")
    assert build.index("msc_rules_replay_begin") < build.index("ngx_http_modsecurity_load") < build.index("msc_rules_replay_end")
    assert "msc_rules_audit_check" in build
    load = body(MODULE, "ngx_http_modsecurity_load")
    assert "NGX_HTTP_MODSECURITY_RULES_REMOTE" in load and "value[0] != '/'" in load
    header = (LIBRARY / "headers/modsecurity/rules_set.h").read_text()
    rules_set = (LIBRARY / "src/rules_set.cc").read_text()
    for symbol, result in (("msc_rules_replay_begin", "void"), ("msc_rules_replay_end", "int"), ("msc_rules_audit_check", "int")):
        assert symbol in header and f'extern "C" {result} {symbol}(' in rules_set
    assert "replay().active" in (LIBRARY / "src/utils/https_client.cc").read_text()
    assert "replay().refused" in (LIBRARY / "src/utils/system.cc").read_text()


def test_an_audit_writer_closes_only_the_files_it_opened():
    """A merge can change the path of an opened log; closing the new name would take the file from the sets that write to it."""
    for writer, opened in (("serial", ("m_opened",)), ("parallel", ("m_opened1", "m_opened2"))):
        source = (LIBRARY / f"src/audit_log/writer/{writer}.cc").read_text()
        closed = re.findall(r"\.close\((\w[\w>-]*)\);", body(source, f"{writer.title()}::~{writer.title()}"))
        assert tuple(closed) == opened


def test_a_failed_geoip_open_keeps_the_database_in_use():
    lookup = body((LIBRARY / "src/utils/geo_lookup.cc").read_text().replace("bool GeoLookup::setDataBase", "GeoLookup::setDataBase"), "GeoLookup::setDataBase")
    assert "MMDB_open(filePath.c_str(), MMDB_MODE_MMAP, &opened)" in lookup
    assert lookup.index("cleanUp();") < lookup.index("mmdb = opened;")


def test_the_parser_leaves_nothing_behind_between_two_loads():
    """A worker parses the rules at every swap: the scanner's static state would grow each time, and survive a failed load."""
    for name in ("seclang-scanner.cc", "seclang-scanner.ll"):
        source = (LIBRARY / "src/parser" / name).read_text(errors="replace")
        end = body(source, "Driver::scan_end ")
        assert "YY_PREVIOUS_STATE = std::stack<int>();" in end and "state_variable_from = 0;" in end
        # yylex_destroy() frees the top buffer only: a load failing inside an include would keep the other files open
        assert end.index("fclose(buffer->yy_input_file);") < end.index("yypop_buffer_state();") < end.index("yylex_destroy();")
    # Driver::parse() returns 1, success, after an exception: a swap must not take the partial rules
    driver = (LIBRARY / "src/parser/driver.cc").read_text()
    caught = driver.split("} catch (...) {")[1].split("return 1;")[0]
    assert "replay().refused" in caught


def test_a_process_without_the_rules_refuses_every_new_transaction():
    """A respawned worker that cannot build the live rules must not inspect with those of the master."""
    assert "void bw_modsec_refuse(int on);" in (CONNECTOR / "ngx_http_modsecurity_common.h").read_text()
    assert "ngx_http_modsecurity_refusing = (on != 0);" in body(ACCESS, "bw_modsec_refuse")
    # the phases are the only place a transaction is created, for the access handler and its precontent fallback
    callers = {path.name: path.read_text().count("ngx_http_modsecurity_create_ctx(r);") for path in CONNECTOR.glob("*.c")}
    assert sum(callers.values()) == 1 and callers["ngx_http_modsecurity_access.c"] == 1
    phases = body(ACCESS, "ngx_http_modsecurity_request_phases")
    refusal = phases.index("return ngx_http_modsecurity_refuse_request(r, ctx);")
    # blocks with "modsecurity off" are left alone; nothing is torn down or created before the refusal
    assert phases.index("mcf->enable != 1") < refusal < phases.index("cln->handler(cln->data);") < phases.index("ngx_http_modsecurity_create_ctx(r);")
    refuse = body(ACCESS, "ngx_http_modsecurity_refuse_request")
    # nginx's own page: an error_page would loop or pass the request that was not inspected on
    assert refuse.index("r->error_page = 1;") < refuse.index("return NGX_HTTP_SERVICE_UNAVAILABLE;")


def test_the_refusal_is_carried_as_a_patch():
    """A dependency refresh makes the tree from upstream and these patches alone."""
    assert "modsecurity-nginx-refuse.patch" in (DEPS / "deps.json").read_text()
    assert "+bw_modsec_refuse(int on)" in (DEPS / "misc/modsecurity-nginx-refuse.patch").read_text()
    assert "+void bw_modsec_refuse(int on);" in (DEPS / "misc/modsecurity-nginx-swap-h.patch").read_text()
