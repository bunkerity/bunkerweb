"""The server templates call the phase files `init_by_lua` loaded; the behaviour tests run what is in those files."""

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src" / "common"
LOAD = re.compile(r'^([ \t]*)(\w+_by_lua)_block( \$\w+)? \{ return require\("bw_phases"\)\["([\w-]+)"\]\(\) \}', re.M)


def _block(match: re.Match) -> str:
    indent, directive, variable, name = match.groups()
    (source,) = [*_SRC.glob(f"confs/bw-lua/{name}.lua"), *_SRC.glob(f"core/*/confs/bw-lua/{name}.lua")]
    return f"{indent}{directive}_block{variable or ''} {{\n{source.read_text(encoding='utf-8')}{indent}}}"


def inline_lua(text: str) -> str:
    """``text`` with every phase file put back in the block that calls it."""
    return LOAD.sub(_block, text)


def read_conf(path: Path) -> str:
    return inline_lua(path.read_text(encoding="utf-8"))
