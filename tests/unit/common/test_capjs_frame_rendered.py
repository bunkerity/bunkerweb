"""The Cap.js challenge frame must stay rendered, only invisible.

A ``display: none`` iframe is not laid out, so Cap's instrumentation measures every text
as zero wide and reports ``geometry_unmeasured``: a site key that blocks automated
browsers then rejects every visitor. Render the real parent template and check the CSS
that applies to the frame.
"""

import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
TEMPLATE = SRC / "common/core/antibot/files/capjs.html"
TEMPLATE_ENGINE = ROOT / "src/deps/src/lua-resty-template/lib/resty/template.lua"


def lua_str(path):
    return "[==[" + str(path) + "]==]"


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
    return frame, rules


def declared(rules):
    """Every value declared for the frame, per property, with inset expanded to its longhands.

    The checks below require all declarations of a property to agree (or none to use a
    forbidden value), so the result does not depend on specificity, source order or
    !important.
    """
    values = {}
    for declarations in rules:
        for name, value in declarations:
            value = value.replace("!important", "").strip()
            if name == "inset":
                parts = value.split()
                # Same expansion as margin: 1 to 4 values for top, right, bottom, left.
                sides = {1: parts * 4, 2: parts * 2, 3: parts + parts[1:2], 4: parts}.get(len(parts), [value] * 4)
                for side, side_value in zip(("top", "right", "bottom", "left"), sides):
                    values.setdefault(side, []).append(side_value)
            else:
                values.setdefault(name, []).append(value)
    return values


def assert_always(values, name, *allowed):
    assert values.get(name), f"#capjs-frame must set {name}"
    assert all(value in allowed for value in values[name]), f"every {name} applied to #capjs-frame must be one of {allowed}, got {values[name]}"


def test_frame_is_rendered_not_display_none():
    frame, rules = frame_and_rules()
    assert "hidden" not in frame and "style" not in frame
    values = declared(rules)
    assert "none" not in values.get("display", []), "display: none stops Cap from measuring text (geometry_unmeasured)"
    assert not {"hidden", "collapse"} & set(values.get("visibility", []))
    assert not {"0", "0px"} & set(values.get("width", []) + values.get("height", []))


def test_frame_keeps_the_viewport_size():
    # Cap compares the frame with the window: keep it fixed and as large as the viewport.
    values = declared(frame_and_rules()[1])
    assert_always(values, "position", "fixed")
    for side in ("top", "right", "bottom", "left"):
        assert_always(values, side, "0", "0px")
    assert_always(values, "width", "100%")
    assert_always(values, "height", "100%")


def test_frame_is_invisible_and_not_interactive():
    frame, rules = frame_and_rules()
    values = declared(rules)
    assert_always(values, "opacity", "0")
    assert_always(values, "pointer-events", "none")
    assert frame.get("aria-hidden") == "true" and frame.get("tabindex") == "-1"
