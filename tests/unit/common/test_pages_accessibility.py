"""Accessibility and small-screen fixes on the block page and the antibot challenge pages (dev 01d09ae4b).

Also pins the template placeholder inventory: every ``{*...*}``, ``{{...}}``, ``{% ... %}`` and
``{-raw-}`` token must survive an edit of these pages, because the Lua renderer fills them at request time.
"""

import collections
import os
import re
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("BW_GUARD_SOURCE_ROOT", Path(__file__).resolve().parents[3])) / "src/common/core"
ERROR = ROOT / "errors/files/error.html"
ANTIBOT = ROOT / "antibot/files"
# capjs_frame.html is an iframe shell with no body styling and no footer.
CHALLENGE_PAGES = ["capjs", "captcha", "hcaptcha", "javascript", "mcaptcha", "recaptcha", "turnstile"]

PLACEHOLDER = re.compile(r"\{\*.*?\*\}|\{\{.*?\}\}|\{%.*?%\}|\{-raw-\}", re.S)
# Counts taken from the pages as they were before this change (HEAD a840a7947).
PLACEHOLDER_COUNTS = {
    "errors/files/error.html": {
        "{% else %}": 6,
        '{% elseif error_type == "client" then %}': 2,
        '{% elseif error_type == "server" then %}': 2,
        "{% elseif error_type == 'client' then %}": 1,
        "{% elseif error_type == 'server' then %}": 1,
        "{% end %}": 6,
        '{% if error_type == "client" then %}': 2,
        '{% if error_type == "server" then %}': 2,
        "{% if error_type == 'client' then %}": 1,
        "{% if error_type == 'server' then %}": 1,
        "{*nonce_style*}": 1,
        "{-raw-}": 10,
        "{{ client_ip }}": 1,
        "{{ error_code }}": 1,
        "{{ error_solution }}": 1,
        "{{ error_text }}": 4,
        "{{ error_title }}": 3,
        "{{ error_type }}": 1,
        "{{ request_id }}": 1,
        "{{ request_time }}": 1,
        "{{ title }}": 4,
    },
    "antibot/files/capjs.html": {"{*antibot_uri*}": 2, "{*nonce_script*}": 2, "{*nonce_style*}": 1, "{-raw-}": 8, "{{next}}": 1},
    "antibot/files/capjs_frame.html": {"{*capjs_sitekey*}": 1, "{*capjs_url*}": 4, "{*nonce_script*}": 4, "{*nonce_style*}": 1, "{-raw-}": 4},
    "antibot/files/captcha.html": {"{*antibot_uri*}": 1, "{*captcha*}": 1, "{*nonce_style*}": 1, "{-raw-}": 6, "{{next}}": 1},
    "antibot/files/hcaptcha.html": {
        "{*antibot_uri*}": 1,
        "{*hcaptcha_sitekey*}": 1,
        "{*nonce_script*}": 3,
        "{*nonce_style*}": 1,
        "{-raw-}": 8,
        "{{next}}": 1,
    },
    "antibot/files/javascript.html": {
        "{*antibot_difficulty*}": 1,
        "{*antibot_uri*}": 1,
        "{*nonce_script*}": 1,
        "{*nonce_style*}": 1,
        "{*random*}": 1,
        "{-raw-}": 8,
        "{{next}}": 1,
    },
    "antibot/files/mcaptcha.html": {
        "{*antibot_uri*}": 1,
        "{*mcaptcha_sitekey*}": 1,
        "{*mcaptcha_url*}": 1,
        "{*nonce_script*}": 2,
        "{*nonce_style*}": 1,
        "{-raw-}": 8,
        "{{next}}": 1,
    },
    "antibot/files/recaptcha.html": {
        "{% else %}": 1,
        "{% end %}": 1,
        "{% if recaptcha_classic then %}": 1,
        "{*antibot_uri*}": 1,
        "{*nonce_script*}": 7,
        "{*nonce_style*}": 1,
        "{*recaptcha_sitekey*}": 7,
        "{-raw-}": 10,
        "{{next}}": 1,
    },
    "antibot/files/turnstile.html": {
        "{*antibot_uri*}": 1,
        "{*nonce_script*}": 2,
        "{*nonce_style*}": 1,
        "{*turnstile_sitekey*}": 1,
        "{-raw-}": 10,
        "{{next}}": 1,
    },
}


def _hex(color):
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) / 255 for i in (0, 2, 4))


def _luminance(rgb):
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(fg, bg):
    a, b = sorted((_luminance(_hex(fg)), _luminance(_hex(bg))), reverse=True)
    return (a + 0.05) / (b + 0.05)


def _search(pattern, text, flags=0):
    m = re.search(pattern, text, flags)
    assert m, f"no match for {pattern}"
    return m.group(1) if m.groups() else m.group(0)


def _root_vars(html):
    return dict(re.findall(r"(--[\w-]+):\s*([^;]+);", _search(r":root\s*\{(.*?)\}", html, re.S)))


def _rule(html, selector):
    m = re.search(re.escape(selector) + r"\s*\{(.*?)\}", html, re.S)
    assert m, f"no rule for {selector}"
    return m.group(1)


@pytest.fixture(scope="module")
def error_html():
    return ERROR.read_text()


# --- error.html ---------------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["ok", "error", "warning"])
def test_error_status_text_contrast(error_html, state):
    v = _root_vars(error_html)
    ratio = contrast(v[f"--color-text-{state}"], v[f"--color-bg-{state}"])
    assert ratio >= 4.5, f"--color-text-{state} on --color-bg-{state}: {ratio:.2f}:1"


def test_error_link_contrast(error_html):
    v = _root_vars(error_html)
    link = _search(r"\n\s*a\s*\{[^}]*?color:\s*(#[0-9a-fA-F]{6})", error_html)
    ratio = contrast(link, v["--color-bg-primary"])
    assert ratio >= 4.5, f"link {link} on the page background: {ratio:.2f}:1"


def test_error_meta_text_is_not_tiny(error_html):
    sizes = [float(s) for s in re.findall(r"font-size:\s*([\d.]+)em", error_html)]
    assert min(sizes) >= 0.75, f"smallest font-size is {min(sizes)}em"


def test_error_icon_does_not_force_a_wide_column(error_html):
    assert not re.search(r"min-width:\s*260px", error_html)
    assert "min-width: min(260px, 80vw)" in error_html
    assert "flex-wrap: wrap" in _rule(error_html, "\n      .card")


def test_error_footer_link_keeps_a_focus_indicator(error_html):
    assert "outline: 0" not in error_html
    assert "footer a:focus-visible" in error_html


def test_error_bunkerweb_links_have_an_accessible_name(error_html):
    links = re.findall(r"<a\b[^>]*bwerror[^>]*>", error_html, re.S)
    assert len(links) == 3  # card logo, footer logo, footer text (the text link has its own name)
    logo_links = [link for link in links if 'class="icon"' in link or 'class="bunker-svg"' in link]
    assert len(logo_links) == 2
    for link in logo_links:
        assert 'aria-label="BunkerWeb"' in link


def test_error_has_no_legacy_flexbox_prefixes(error_html):
    assert not re.search(r"-webkit-box|-ms-flex", error_html)


def test_error_svgs_are_compact(error_html):
    """Each artwork SVG sits on one line behind prettier-ignore; Prettier would otherwise expand it 2x."""
    assert error_html.count("<!-- prettier-ignore -->") >= 9
    assert "xmlns:xlink" not in error_html


# --- antibot pages -------------------------------------------------------------------------------


@pytest.mark.parametrize("page", CHALLENGE_PAGES)
def test_challenge_body_uses_dynamic_viewport_height(page):
    html = (ANTIBOT / f"{page}.html").read_text()
    body = _rule(html, "\n      body")
    assert "min-height: 100vh;" in body
    # the dvh declaration must come after the vh fallback
    assert body.index("min-height: 100vh;") < body.index("min-height: 100dvh;")


@pytest.mark.parametrize("page", CHALLENGE_PAGES)
def test_challenge_footer_logo_has_an_accessible_name(page):
    html = (ANTIBOT / f"{page}.html").read_text()
    anchors = re.findall(r"<a\b[^>]*class=\"bunker-svg\"[^>]*>", html, re.S)
    assert len(anchors) == 1
    assert 'aria-label="BunkerWeb"' in anchors[0]


def test_captcha_input_does_not_get_mobile_text_help():
    html = (ANTIBOT / "captcha.html").read_text()
    field = _search(r"<input\b[^>]*name=\"captcha\"[^>]*>", html, re.S)
    for attr in ('autocomplete="off"', 'autocapitalize="off"', 'autocorrect="off"', 'spellcheck="false"'):
        assert attr in field


def test_captcha_input_border_is_visible():
    html = (ANTIBOT / "captcha.html").read_text()
    rule = _rule(html, 'article div form input[type="text"]')
    border = _search(r"border:\s*1px solid (#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3});", rule)
    if len(border) == 4:
        border = "#" + "".join(c * 2 for c in border[1:])
    assert contrast(border, "#ffffff") >= 3, f"input border {border} on the white field"


def test_recaptcha_badge_does_not_cover_the_footer():
    html = (ANTIBOT / "recaptcha.html").read_text()
    assert ".grecaptcha-badge" in html
    assert "visibility: hidden" in _rule(html, ".grecaptcha-badge")
    # Google allows hiding the badge only while the page shows its disclosure.
    assert "This site is protected by reCAPTCHA" in html


# --- placeholders --------------------------------------------------------------------------------


def _inventory(path):
    return collections.Counter(re.sub(r"\s+", " ", m) for m in PLACEHOLDER.findall(path.read_text()))


@pytest.mark.parametrize("rel", sorted(PLACEHOLDER_COUNTS))
def test_page_keeps_its_placeholders(rel):
    assert _inventory(ROOT / rel) == collections.Counter(PLACEHOLDER_COUNTS[rel])
