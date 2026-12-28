"""Every ``ngx.var.<name> = ...`` in core Lua names a variable nginx lets Lua assign.

lua-nginx-module assigns a variable only when it has a set handler (a ``set`` directive creates one)
or an index, and nginx indexes a variable only when the configuration reads it. A variable declared by
a ``map`` that nothing reads has neither: the write fails at request time with
``variable "<name>" cannot be assigned a value``. ``$auth_user`` was declared that way in 1.6.20 and
authbasic's access phase aborted on every good login (the request was still served, the counters and
the ``authentications`` record after the write were lost).

The rule, per assigned name and per context (http Lua against the http confs, stream Lua against the
stream confs): a ``set $<name>`` declaration, or both a ``map ... $<name> {`` declaration and a read
of ``$<name>`` anywhere else in that context. A name with neither fails, whoever reads it: a read
alone does not make a built-in such as ``$host`` writable.

This is a static check on the sources, not nginx. It does not see a name built at runtime
(``ngx.var[key] = ...``), a variable declared by a PRO plugin's own conf, a conf rendered from a Jinja
condition that is off, or a core plugin Lua file that also runs in the stream context (those count as
http); the real answer is ``nginx -t`` plus a request on a live stack.
"""

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
REAL_HTTP_CONF = CONFS / "http.conf"
HTTP_CONF = Path(os.environ.get("BW_UNIT_HTTP_CONF") or REAL_HTTP_CONF)

# `var.` alone too: helpers.lua writes the $bw_* variables through `local var = ngx.var`.
ASSIGN = re.compile(r"\bvar\.([A-Za-z_]\w*)\s*=(?!=)")
JINJA_COMMENT = re.compile(r"\{#.*?#\}", re.S)
NOT_BRACES = re.compile(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}|#[^\n]*", re.S)
CONTEXT_BLOCK = re.compile(r"^(http|stream)\s*\{", re.M)


def context_of(path):
    """``stream`` for a conf under a stream directory or named after one, else ``http``."""
    parts = path.relative_to(CONFS).parts if path.is_relative_to(CONFS) else path.relative_to(next(p for p in path.parents if p.name == "confs")).parts
    return "stream" if any("stream" in part for part in parts) else "http"


def context_texts(path, text):
    """``[(context, text)]`` of one conf. ``nginx.conf`` holds an ``http { }`` and a ``stream { }`` block, each
    counted in its own context; what sits outside them (``load_module``, ``events``, the includes that
    pull the other confs in) declares and reads no variable, so it counts for neither. Any other conf is
    one text in the context ``context_of`` gives it."""
    if path.name != "nginx.conf" or not CONTEXT_BLOCK.search(text):
        return [(context_of(path), text)]
    # Braces of Jinja tags and comments are blanked (same length) so only nginx braces are counted.
    masked = NOT_BRACES.sub(lambda m: " " * len(m.group()), text)
    blocks = []
    for header in CONTEXT_BLOCK.finditer(masked):
        depth, end = 1, header.end()
        while depth and end < len(masked):
            depth += {"{": 1, "}": -1}.get(masked[end], 0)
            end += 1
        assert not depth, f"unclosed {header.group(1)} block in {path.name}"
        start, stop = header.end(), end - 1
        blocks.append((header.group(1), text[start:stop]))
    return blocks


def code_lines(text):
    """The lines of ``text`` that are not a ``#`` or ``--`` comment, Jinja comments removed."""
    for line in JINJA_COMMENT.sub("", text).splitlines():
        if not line.lstrip().startswith(("#", "--")):
            yield re.sub(r"\s#.*$", "", line)


def lua_assignments():
    """``{(context, name): {files}}`` for every ``ngx.var.<name> =`` in core Lua and conf Lua blocks."""
    files = list((ROOT / "src" / "common" / "core").glob("*/*.lua")) + list((ROOT / "src" / "bw" / "lua").rglob("*.lua"))
    files += list(CONFS.rglob("*.conf"))
    # The server blocks' Lua lives in files init_by_lua loads for the confs.
    files += list(CONFS.glob("bw-lua/*.lua")) + list((ROOT / "src" / "common" / "core").glob("*/confs/bw-lua/*.lua"))
    found = {}
    for path in files:
        texts = context_texts(path, path.read_text()) if path.suffix == ".conf" or "bw-lua" in path.parts else [("http", path.read_text())]
        for context, text in texts:
            for line in code_lines(text):
                for name in ASSIGN.findall(line):
                    found.setdefault((context, name), set()).add(path.relative_to(ROOT).as_posix())
    return found


def conf_texts(http_conf_text=None, nginx_conf_text=None):
    """``[(context, text)]`` of every conf; ``http_conf_text`` or the ``BW_UNIT_HTTP_CONF`` file stands in for ``http.conf``,
    ``nginx_conf_text`` for ``nginx.conf``."""
    files = list(CONFS.rglob("*.conf")) + list((ROOT / "src" / "common" / "core").glob("*/confs/**/*.conf"))
    stand_in = HTTP_CONF.read_text() if http_conf_text is None else http_conf_text
    stand_ins = {REAL_HTTP_CONF: stand_in, CONFS / "nginx.conf": nginx_conf_text}
    return [pair for path in files for pair in context_texts(path, path.read_text() if stand_ins.get(path) is None else stand_ins[path])]


def declarations_and_reads(name, context, confs):
    """``(sets, maps, reads)`` of ``$name`` over the confs of ``context``. A ``set $name`` gives a handler,
    ``map <source> $name {`` declares it without one, and every other ``$name`` is a read: the source of
    a map counts, the ``$name`` being declared does not."""
    sets = maps = reads = 0
    var = rf"\$\{{?{name}\b"
    for conf_context, text in confs:
        if conf_context != context:
            continue
        for line in code_lines(text):
            if declared := re.match(rf"^\s*set\s+{var}(.*)", line):
                sets += 1
                reads += len(re.findall(var, declared.group(1)))
            elif declared := re.match(rf"^\s*map\s+(\S+)\s+{var}\s*\{{", line):
                maps += 1
                reads += len(re.findall(var, declared.group(1)))
            else:
                reads += len(re.findall(var, line))
    return sets, maps, reads


def problems(assigned, confs):
    """One message per assigned ``(context, name)`` that nginx would refuse to let Lua write."""
    broken = []
    for (context, name), files in sorted(assigned.items()):
        sets, maps, reads = declarations_and_reads(name, context, confs)
        where = f"${name} (assigned in {', '.join(sorted(files))}, {context} context)"
        if sets or (maps and reads):
            continue
        if maps:
            broken.append(f"{where} is declared by a map that nothing reads, nginx never indexes it")
        else:
            broken.append(f"{where} has no set or map declaration in the {context} confs, nginx has no assignable variable of that name")
    return broken


def without_block(text, header):
    """``text`` without the ``{ ... }`` block whose first line is ``header`` (blocks here do not nest)."""
    stripped = re.sub(rf"^{re.escape(header)}\s*\{{.*?^\}}\n", "", text, flags=re.S | re.M)
    assert stripped != text, f"block {header!r} not found in http.conf"
    return stripped


def real_confs(transform, nginx_conf_text=None):
    """The tree's confs with ``transform`` applied to the text of http.conf."""
    return conf_texts(transform(REAL_HTTP_CONF.read_text()), nginx_conf_text)


def test_the_scan_sees_the_known_assignments():
    names = lua_assignments()
    assert {("http", "auth_user"), ("http", "bw_auth_user"), ("http", "bw_country")} <= set(names)


def test_every_variable_core_lua_assigns_can_be_assigned():
    broken = problems(lua_assignments(), conf_texts())
    assert not broken, "\n".join(broken)


def test_a_removed_map_declaration_fails():
    confs = real_confs(lambda text: without_block(without_block(text, 'map "" $auth_user'), "map $auth_user $bw_auth_user_indexed"))
    broken = problems(lua_assignments(), confs)
    assert any("$auth_user" in line and "no set or map declaration" in line for line in broken), broken


def test_a_removed_read_fails():
    """The original defect: ``map "" $auth_user`` stays, the one read of it goes."""
    confs = real_confs(lambda text: without_block(text, "map $auth_user $bw_auth_user_indexed"))
    assert declarations_and_reads("auth_user", "http", confs)[1:] == (1, 0)
    broken = problems(lua_assignments(), confs)
    assert any("$auth_user" in line and "map that nothing reads" in line for line in broken), broken


def test_a_read_in_the_other_context_does_not_count():
    confs = [("http", 'map "" $auth_user {\n\tdefault "";\n}\n'), ("stream", 'map $auth_user $other {\n\tdefault "";\n}\n')]
    broken = problems({("http", "auth_user"): {"authbasic.lua"}}, confs)
    assert broken and "map that nothing reads" in broken[0], broken


def test_nginx_conf_is_split_by_block():
    text = (CONFS / "nginx.conf").read_text()
    http, stream = (block for _, block in context_texts(CONFS / "nginx.conf", text))
    assert "/etc/nginx/http/*.conf" in http and "/etc/nginx/stream/*.conf" not in http
    assert "/etc/nginx/stream/*.conf" in stream and "/etc/nginx/http/*.conf" not in stream
    nested = "http {\n{% if a %}\n\tmap $x $y {\n\t\tdefault {{ v }};\n\t}\n{% endif %}\n# }\n}\nstream {\n\tset $z 1;\n}\n"
    assert [(c, "$y" in t, "$z" in t) for c, t in context_texts(CONFS / "nginx.conf", nested)] == [("http", True, False), ("stream", False, True)]


def test_a_declaration_and_read_only_in_the_stream_block_do_not_index_http():
    """nginx.conf has an http and a stream block: with the http indexing map gone, a map plus a read added
    in its stream block must not make the http ``$auth_user`` indexed."""
    nginx_conf = (CONFS / "nginx.conf").read_text()
    injected = nginx_conf.replace(
        "stream {\n", 'stream {\n\tmap "" $auth_user {\n\t\tdefault "";\n\t}\n\tmap $auth_user $stream_only_read {\n\t\tdefault "";\n\t}\n', 1
    )
    assert injected != nginx_conf
    confs = real_confs(lambda text: without_block(text, "map $auth_user $bw_auth_user_indexed"), injected)
    broken = problems(lua_assignments(), confs)
    assert any("$auth_user" in line and "http context" in line and "map that nothing reads" in line for line in broken), broken
    assert declarations_and_reads("auth_user", "http", confs)[1:] == (1, 0)
    assert declarations_and_reads("auth_user", "stream", confs)[1:] == (1, 1)


def test_a_write_to_a_built_in_fails():
    """``$host`` is read all over the confs, which makes it indexed but not writable."""
    confs = conf_texts()
    assert declarations_and_reads("host", "http", confs)[2] > 0
    broken = problems({("http", "host"): {"fake.lua"}}, confs)
    assert broken and "$host" in broken[0] and "no set or map declaration" in broken[0], broken


def test_a_removed_set_fails():
    confs = [(context, re.sub(r"^\s*set\s+\$bw_country\b.*$", "", text, flags=re.M)) for context, text in conf_texts()]
    broken = problems(lua_assignments(), confs)
    assert any("$bw_country" in line for line in broken), broken


def test_stream_lua_is_checked_against_the_stream_confs():
    confs = conf_texts()
    assert problems({("stream", "is_whitelisted"): {"preread.lua"}}, confs) == []
    broken = problems({("stream", "auth_user"): {"preread.lua"}}, confs)
    assert broken and "stream context" in broken[0], broken
