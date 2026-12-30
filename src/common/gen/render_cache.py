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
from typing import Callable, Optional

from jinja2 import DictLoader, Environment, TemplateNotFound, __version__ as jinja_version

from instance_state import open_regular_read  # type: ignore
from logger import getLogger  # type: ignore

logger = getLogger("TEMPLATOR")
# Jinja can import arbitrary Python. Only these reviewed sources have the inputs recorded below.
REVIEWED_TEMPLATES = "9d6b7089a797a20685ee2911226c7282806431dcbb14e1ad631466fb8312a621"
PATH_READS = {"is_file", "is_dir", "iterdir", "read_text"}


def digest(value):
    # The iteration order of settings and directory entries can affect emitted directives.
    return sha256(dumps(value).encode()).hexdigest()


class ServiceEnvironment(Environment):
    """Observe the actual results consumed by templates, including negative probes."""

    observer: Optional[Callable] = None

    def getattr(self, obj, attribute):
        if self.observer is not None and isinstance(obj, Path) and attribute in PATH_READS:
            return partial(self.observer, attribute, str(obj))
        return super().getattr(obj, attribute)


class RenderCache:
    @classmethod
    def prepare(cls, path, templator, servers, templates, curve):
        env = templator._jinja_env
        try:
            sources = {name: env.loader.get_source(env, name)[0] for name in sorted(templates)}
            source_digest = digest(sources)
            if source_digest != REVIEWED_TEMPLATES:
                logger.info(f"Unrecognized templates ({source_digest}), rendering all services")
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
                    REVIEWED_TEMPLATES,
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
        env.loader = DictLoader(sources)
        return cls(path, shared, servers, templator._service_paths, templator.is_custom_conf)

    def __init__(self, path, shared, servers, templates, is_custom_conf):
        self.path = path
        self.shared = shared.encode()
        self.is_custom_conf = is_custom_conf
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
            rows = loads(payload)
            if not isinstance(rows, dict) or set(rows) != set(servers):
                return
            names = set(templates)
            for key, reads, outputs in rows.values():
                if (
                    not isinstance(key, str)
                    or not isinstance(reads, list)
                    or not isinstance(outputs, dict)
                    or outputs.keys() != names
                    or not all(isinstance(s, str) for s in outputs.values())
                ):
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
            payload = dumps(self.rows).encode()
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

    def lookup(self, server, key):
        previous = self.rows.get(server)
        self.reads = []
        if previous and previous[0] == key:
            with suppress(OSError, ValueError):
                for op, name, expected in previous[1]:
                    self.observe(op, name)
                    if self.reads[-1][2] != expected:
                        break
                else:
                    return previous[2]
            self.reads = []
        return None
