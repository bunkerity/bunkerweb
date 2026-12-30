"""Reuse complete service renders in the worker's private, freshly built trees."""

from contextlib import suppress
from functools import partial
from hashlib import sha256
from json import dumps, loads
from locale import getpreferredencoding
from os import fdopen, fstat, geteuid, replace
from pathlib import Path
from stat import S_IMODE
from sys import version
from tempfile import NamedTemporaryFile
from typing import Optional

from jinja2 import ChoiceLoader, DictLoader, Environment, TemplateNotFound, TemplateSyntaxError, __version__ as jinja_version, nodes

from instance_state import open_regular_read  # type: ignore
from logger import getLogger  # type: ignore

logger = getLogger("TEMPLATOR")
PATH_READS = {"is_file", "is_dir", "iterdir", "read_text"}
FUNCTIONS = {"import", "range", "namespace", "resolve_ssl_ecdh_curve", "is_custom_conf", "normalize_memory_size", "has_variable", "has_service_with"}
METHODS = PATH_READS | {
    "Path",
    "joinpath",
    "loads",
    "dumps",
    "match",
    "escape",
    "sub",
    "get",
    "items",
    "append",
    "split",
    "rsplit",
    "lower",
    "strip",
    "rstrip",
    "startswith",
    "endswith",
    "replace",
    "isdigit",
}
FILTERS = {"trim", "join", "tojson", "lower", "default", "length", "sort", "replace", "int"}
SYNTAX = {
    nodes.TemplateData,
    nodes.Const,
    nodes.Output,
    nodes.Compare,
    nodes.Operand,
    nodes.If,
    nodes.Assign,
    nodes.And,
    nodes.CondExpr,
    nodes.For,
    nodes.Or,
    nodes.Concat,
    nodes.Mul,
    nodes.Slice,
    nodes.Add,
    nodes.List,
    nodes.Tuple,
    nodes.With,
    nodes.Not,
    nodes.Keyword,
    nodes.Neg,
    nodes.Dict,
    nodes.Pair,
    nodes.Getattr,
    nodes.Getitem,
    nodes.Call,
    nodes.Filter,
    nodes.Test,
    nodes.NSRef,
    nodes.Name,
    nodes.Include,
    nodes.Extends,
    nodes.Block,
}


def digest(value):
    # The iteration order of settings and directory entries can affect emitted directives.
    return sha256(dumps(value).encode()).hexdigest()


def _tracked(tree, dependencies):
    """Only settings, local expressions, known helpers and observable reads may contribute to a reusable output."""
    parents = {child: parent for parent in (tree, *tree.find_all(nodes.Node)) for child in parent.iter_child_nodes()}
    local = {n.name for n in parents if isinstance(n, nodes.Name) and n.ctx in {"store", "param"}}
    modules = {
        n.target.name
        for n in parents
        if isinstance(n, nodes.Assign)
        and isinstance(n.target, nodes.Name)
        and isinstance(n.node, nodes.Call)
        and isinstance(n.node.node, nodes.Name)
        and n.node.node.name == "import"
    }
    if local & (FUNCTIONS | {"random", "read_lines", "cycler", "lipsum", "joiner", "dict", "self", "super", "loop"}):
        return False
    for node, parent in parents.items():
        if type(node) not in SYNTAX:
            return False
        called = isinstance(parent, nodes.Call) and parent.node is node
        if isinstance(node, nodes.Name):
            if node.name in modules and node.ctx == "load" and not isinstance(parent, nodes.Getattr):
                return False
            if node.name in FUNCTIONS:
                if not called:
                    return False
            elif node.name in {"plugin_conf_contexts", "STREAM_REUSEPORT_PORTS"}:
                # Set iteration order varies between interpreters. Only membership is stable.
                if isinstance(parent, nodes.Filter) and parent.name == "default":
                    parent = parents[parent]
                if not isinstance(parent, nodes.Operand) or parent.op != "in":
                    return False
            elif not node.name.isupper() and node.name not in local and node.name not in {"all", "global_config", "mtls_cache_digest"}:
                return False
        elif isinstance(node, nodes.Getattr):
            if node.attr not in (METHODS if called else {"list", "pages", "value", "name"}):
                return False
        elif isinstance(node, nodes.NSRef):
            if node.name not in local or node.attr not in {"list", "pages", "value"}:
                return False
        elif isinstance(node, nodes.Getitem):
            if isinstance(node.arg, nodes.Const) and isinstance(node.arg.value, str) and not node.arg.value.isupper():
                return False
            if not isinstance(node.arg, (nodes.Const, nodes.Neg, nodes.Slice)) and not isinstance(node.node, nodes.Dict):
                if not isinstance(node.node, nodes.Name) or node.node.name not in {"all", "global_config"}:
                    return False
        elif isinstance(node, (nodes.Call, nodes.Filter, nodes.Test)):
            if node.dyn_args or node.dyn_kwargs:
                return False
            if isinstance(node, nodes.Filter):
                # sort and join can perform additional attribute lookups.
                if node.name not in FILTERS or node.kwargs or (node.name == "sort" and node.args) or (node.name == "join" and len(node.args) > 1):
                    return False
            elif isinstance(node, nodes.Test):
                if node.name != "defined":
                    return False
            elif isinstance(node.node, nodes.Name):
                if node.node.name not in FUNCTIONS or (node.kwargs and node.node.name != "namespace"):
                    return False
                if node.node.name == "import":
                    if len(node.args) != 1 or not isinstance(node.args[0], nodes.Const) or node.args[0].value not in {"pathlib", "re", "json"} or node.kwargs:
                        return False
                    if not isinstance(parent, nodes.Getattr) and not (isinstance(parent, nodes.Assign) and isinstance(parent.target, nodes.Name)):
                        return False
            elif isinstance(node.node, nodes.Getattr):
                method = node.node.attr
                if node.kwargs and (method != "dumps" or any(k.key != "ensure_ascii" for k in node.kwargs)):
                    return False
                if method in PATH_READS and node.args:
                    return False
                if method == "iterdir" and not (isinstance(parent, nodes.For) and parent.iter is node):
                    return False
                if method == "replace" and len(node.args) not in (2, 3):  # str.replace
                    return False
            else:
                return False
        elif isinstance(node, (nodes.Include, nodes.Extends)):
            if isinstance(node, nodes.Include) and not node.with_context:
                return False
            if not isinstance(node.template, nodes.Const) or not isinstance(node.template.value, str):
                return False
            dependencies.append(node.template.value)
    return True


def template_keys(env, sources, templates):
    """Fingerprint each resolved source and its literal dependencies. Missing, cyclic or untracked inputs disqualify their callers."""
    keys = {}

    def key(name):
        if name not in keys:
            keys[name] = None
            if name in sources:
                dependencies = []
                if _tracked(env.parse(sources[name]), dependencies):
                    children = [key(child) for child in dependencies]
                    if all(children):
                        keys[name] = digest([sources[name], children])
        return keys[name]

    tracked = {}
    for name in templates:
        with suppress(TemplateSyntaxError, RecursionError):
            if signature := key(name):
                tracked[name] = signature
    return tracked


class ServiceEnvironment(Environment):
    """Observe the actual results consumed by templates, including negative probes."""

    observer: Optional["RenderCache"] = None

    def getattr(self, obj, attribute):
        if self.observer is not None and self.observer.tracking and isinstance(obj, Path) and attribute in PATH_READS:
            return partial(self.observer.observe, attribute, str(obj))
        return super().getattr(obj, attribute)

    def getitem(self, obj, argument):
        # Jinja falls back to Python attributes on a missing subscript. A computed key must actually be a mapping lookup.
        if self.observer is not None and self.observer.tracking and isinstance(argument, str) and (not isinstance(obj, dict) or argument not in obj):
            self.observer.tracking = False
        return super().getitem(obj, argument)


class RenderCache:
    @classmethod
    def prepare(cls, path, templator, servers, templates, curve):
        env = templator._jinja_env
        try:
            sources = {name: env.loader.get_source(env, name)[0] for name in sorted(templates)}
            keys = template_keys(env, sources, templator._service_paths)
            if not keys:
                return None

            gen = Path(__file__).resolve().parent
            release = gen.parent / "VERSION"
            if gen.parent.name == "common" and not release.is_file():
                release = gen.parent.parent / "VERSION"  # source checkout
            files = [release, gen / "Templator.py", gen / "main.py", Path(__file__), templator._core / "order.json"]
            for root in (templator._core, templator._plugins, templator._pro_plugins):
                files.extend(sorted(root.glob("*/plugin.json")))
            shared = digest(
                [
                    version,
                    jinja_version,
                    getpreferredencoding(False),
                    [(str(file), sha256(file.read_bytes()).hexdigest()) for file in files],
                    env.loader.searchpath,
                    sorted(templator._global_templates),
                    sorted(templator._base_template_vars["plugin_conf_contexts"]),
                    templator._global_only_full_config,
                    templator._base_template_vars["mtls_cache_digest"],
                    curve,
                    templator._target,
                    servers,
                ]
            )
            path.parent.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError, TypeError, TemplateNotFound):
            return None

        # Use precisely the sources checked above, including in the forked workers.
        env.loader = ChoiceLoader([DictLoader(sources), env.loader])
        return cls(path, shared, servers, keys, templator.is_custom_conf)

    def __init__(self, path, shared, servers, keys, is_custom_conf):
        self.path = path
        self.shared = shared.encode()
        self.is_custom_conf = is_custom_conf
        self.keys = keys
        self.tracking = False
        self.reads = []
        self.rows = {}
        try:
            with fdopen(open_regular_read(path), "rb") as stream:
                info = fstat(stream.fileno())
                if info.st_uid != geteuid() or S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
                    return
                signature = stream.read(64)
                payload = stream.read()
            if signature != self._signature(payload):
                return
            signatures, rows = loads(payload)
            if not isinstance(signatures, dict) or not isinstance(rows, dict) or set(rows) != set(servers):
                return
            for key, outputs in rows.values():
                if not isinstance(key, str) or not isinstance(outputs, dict):
                    return
                for template in list(outputs):
                    if template not in keys or signatures.get(template) != keys[template]:
                        del outputs[template]
                        continue
                    reads, content = outputs[template]
                    if not isinstance(reads, list) or not isinstance(content, str):
                        return
                    for op, name, _ in reads:
                        if not isinstance(name, str) or (op != "custom" and op not in PATH_READS):
                            return
            self.rows = rows
        except (OSError, TypeError, ValueError, RecursionError):
            return

    def _signature(self, payload):
        checksum = sha256(self.shared)
        checksum.update(payload)
        return checksum.hexdigest().encode()

    def save(self):
        """Called only after installation. Losing cache state must not fail the push."""
        try:
            payload = dumps([self.keys, self.rows]).encode()
            stream = NamedTemporaryFile(prefix=".bw-render-", dir=self.path.parent, delete=False)
            try:
                with stream:
                    stream.write(self._signature(payload))
                    stream.write(payload)
                replace(stream.name, self.path)
            finally:
                Path(stream.name).unlink(missing_ok=True)
        except OSError as exc:
            logger.warning(f"Could not save rendered services ({exc.errno})")

    def observe(self, op, name):
        if op == "custom":
            result = self.is_custom_conf(name)
            if not isinstance(name, str):
                self.tracking = False
        elif op == "iterdir":
            result = list(Path(name).iterdir())
        else:
            result = getattr(Path(name), op)()
        value = result
        if op == "iterdir":
            value = digest([str(p) for p in result])
        elif op == "read_text":
            value = digest(result)
        self.reads.append((op, name, value))
        return result

    def unchanged(self, reads):
        self.reads = []
        with suppress(OSError, ValueError):
            for op, name, expected in reads:
                self.observe(op, name)
                if self.reads[-1][2] != expected:
                    return False
            return True
        return False

    def lookup(self, server, key):
        previous = self.rows.get(server)
        if previous and previous[0] == key:
            return previous[1]
        return {}
