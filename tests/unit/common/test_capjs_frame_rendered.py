"""The Cap.js challenge frame must stay rendered, only invisible.

A ``display: none`` iframe is not laid out, so Cap's instrumentation measures every text
as zero wide and reports ``geometry_unmeasured``: a site key that blocks automated
browsers then rejects every visitor. Render the real parent template and check the CSS
that applies to the frame.
"""

import re
import subprocess
from html.parser import HTMLParser

import pytest
from _t2_helpers import LUA, ROOT, SRC, lua_str

TEMPLATE = SRC / "common/core/antibot/files/capjs.html"
TEMPLATE_ENGINE = ROOT / "src/deps/src/lua-resty-template/lib/resty/template.lua"
pytestmark = pytest.mark.skipif(LUA is None, reason="Lua is required to render Antibot templates")


def render():
    result = subprocess.run(
        [LUA, "-"],
        input=f"""
local template = dofile({lua_str(TEMPLATE_ENGINE)})
io.write(template.process_file({lua_str(TEMPLATE)}, {{
    antibot_uri = '/challenge', next = '/page',
    nonce_script = 'script-nonce', nonce_style = 'style-nonce',
}}))
""",
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    return result.stdout


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.frames, self.styles, self._style = [], [], None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "iframe" and attrs.get("id") == "capjs-frame":
            self.frames.append(attrs)
        elif tag == "style":
            # Keep every <style>, even one without a nonce, so the nonce check sees it.
            self._style = [attrs.get("nonce"), ""]
            self.styles.append(self._style)

    def handle_endtag(self, tag):
        if tag == "style":
            self._style = None

    def handle_data(self, data):
        if self._style is not None:
            self._style[1] += data


def css_rules(css):
    """Yield (selector, declarations) for every rule, including those inside @media."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    depth, start, prelude = 0, 0, ""
    for index, char in enumerate(css):
        if char == "{":
            if depth == 0:
                prelude, start = css[:index].rsplit("}", 1)[-1].strip(), index + 1
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                body = css[start:index]
                if prelude.startswith("@"):
                    yield from css_rules(body)
                else:
                    declarations = []
                    for item in body.split(";"):
                        if ":" in item:
                            name, value = item.split(":", 1)
                            declarations.append((name.strip().lower(), value.strip().lower()))
                    yield prelude, declarations


def matches_frame(selector, frame):
    """Simple compound selectors only: tag, #id and .class in any combination."""
    classes = set(frame.get("class", "").split())
    for part in (piece.strip() for piece in selector.split(",")):
        if not re.fullmatch(r"[a-z]*(?:[#.][\w-]+)*", part):
            continue
        tag = re.match(r"[a-z]*", part).group()
        ids = re.findall(r"#([\w-]+)", part)
        needed = set(re.findall(r"\.([\w-]+)", part))
        if (not tag or tag == "iframe") and all(i == frame.get("id") for i in ids) and needed <= classes and (tag or ids or needed):
            return True
    return False


def frame_and_rules():
    page = Page(render())
    assert len(page.frames) == 1, "capjs.html must embed exactly one #capjs-frame"
    assert page.styles, "capjs.html must style the frame from a nonced <style> block"
    assert all(nonce == "style-nonce" for nonce, _ in page.styles), "every <style> must carry the CSP nonce"
    frame = page.frames[0]
    rules = [declarations for _, css in page.styles for selector, declarations in css_rules(css) if matches_frame(selector, frame)]
    for declarations in rules:
        for name, value in declarations:
            # Without !important, source order alone decides which declaration wins.
            assert "!important" not in value.replace(" ", ""), f"#capjs-frame must not use !important ({name}: {value})"
    return frame, rules


def effective(rules):
    """Values that apply to the frame, in source order; inset expands to its longhands."""
    applied = {}
    for declarations in rules:
        for name, value in declarations:
            if name == "inset":
                parts = value.split()
                # Same expansion as margin: 1 to 4 values for top, right, bottom, left.
                top, right, bottom, left = {1: parts * 4, 2: parts * 2, 3: parts + parts[1:2], 4: parts}.get(len(parts), [None] * 4)
                applied.update(top=top, right=right, bottom=bottom, left=left)
            else:
                applied[name] = value
    return applied


def test_frame_is_rendered_not_display_none():
    frame, rules = frame_and_rules()
    assert "hidden" not in frame and "style" not in frame
    applied = effective(rules)
    assert applied.get("display") != "none", "display: none stops Cap from measuring text (geometry_unmeasured)"
    assert applied.get("visibility") not in ("hidden", "collapse")
    assert applied.get("width") not in ("0", "0px") and applied.get("height") not in ("0", "0px")


def test_frame_keeps_the_viewport_size():
    # Cap compares the frame with the window: keep it fixed and as large as the viewport.
    _, rules = frame_and_rules()
    applied = effective(rules)
    assert applied.get("position") == "fixed"
    assert all(applied.get(side) in ("0", "0px") for side in ("top", "right", "bottom", "left")), "the frame must start at the viewport edges"
    assert applied.get("width") == "100%" and applied.get("height") == "100%"


def test_frame_is_invisible_and_not_interactive():
    frame, rules = frame_and_rules()
    applied = effective(rules)
    assert applied.get("opacity") == "0"
    assert applied.get("pointer-events") == "none"
    assert frame.get("aria-hidden") == "true" and frame.get("tabindex") == "-1"
