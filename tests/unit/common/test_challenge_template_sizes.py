"""Static byte ceilings on the block and challenge pages: shipped template size plus five percent.

These are source sizes, not rendered wire sizes. ``error.html`` is served on every block, so its
ceiling is the one that matters: the 1.7 page carries the same artwork as dev's, with the SVGs on
one line behind ``prettier-ignore`` and the legacy ``-webkit-box``/``-ms-flexbox`` prefixes gone
(5803f00dd). Prettier re-expanding those SVGs, or the prefixes coming back, doubles it.
"""

import os
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("BW_GUARD_SOURCE_ROOT", Path(__file__).resolve().parents[3]))
CEILINGS = {
    "errors/files/error.html": 69797,
    "antibot/files/capjs.html": 17270,
    "antibot/files/capjs_frame.html": 2142,
    "antibot/files/captcha.html": 13888,
    "antibot/files/hcaptcha.html": 17083,
    "antibot/files/javascript.html": 24857,
    "antibot/files/mcaptcha.html": 16756,
    "antibot/files/recaptcha.html": 21891,
    "antibot/files/turnstile.html": 20517,
}


@pytest.mark.parametrize("path,ceiling", CEILINGS.items())
def test_template_byte_ceiling(path, ceiling):
    size = (ROOT / "src/common/core" / path).stat().st_size
    assert size <= ceiling, f"{path}: {size} bytes exceeds {ceiling}"
