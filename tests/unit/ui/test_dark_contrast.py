"""Dark theme: text that WCAG AA (4.5:1 for small text) must keep legible, checked from the shipped CSS tokens.

Wave 28 D-16: the Online / Up pill is `.bg-label-bw-green`, a 25% green wash with green text. The light-theme rule
darkens the text by 10%; in dark that made it 4.17:1.
"""

import re

from _css import overrides_css

GROUND = (0x0D, 0x2F, 0x45)  # --bs-body-bg in dark, tokens.css / dark-mode.css
GREEN_RGB = (46, 172, 104)  # --bs-bw-green-rgb, not redefined per theme
WASH = 0.25  # .bg-label-bw-green background alpha


def _luminance(rgb):
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(fg, bg):
    hi, lo = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _hex(value):
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def test_the_dark_online_pill_text_meets_aa_on_its_green_wash():
    css = overrides_css()
    dark_green = re.search(r'\[data-bs-theme="dark"\][^{]*\{[^}]*--bs-bw-green:\s*(#[0-9a-fA-F]{6})', css).group(1)
    rule = re.search(r'\[data-bs-theme="dark"\] \.bg-label-bw-green\s*\{([^}]*)\}', css)
    assert rule, "dark has no rule of its own: the light rule's 10% darkening applies"
    assert re.search(r"color:\s*var\(--bs-bw-green\)\s*;", rule.group(1))

    wash = tuple(WASH * green + (1 - WASH) * ground for green, ground in zip(GREEN_RGB, GROUND))
    assert _ratio(_hex(dark_green), wash) >= 4.5
