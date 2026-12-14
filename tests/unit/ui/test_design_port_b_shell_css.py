"""Wave 29 lane DB-02, the CSS half: design tokens (S10), readability tokens (S9), motion (S5), home row (H5), setup key (TO1), setup groups (SE1).

These are pure CSS and markup rows, so there was nothing to fail first; each test pins what the row built (or, for SE1, what was already shipped) so that
a later lane cannot undo it without a red test.
"""

import re

from _css import REPO, STATIC, overrides_css

TEMPLATES = REPO / "src/ui/app/templates"
PAGES = STATIC / "css/pages"

# The kit's tokens.css names that the shipped sheets did not define before this lane.
KIT_TOKENS = (
    "--bw-bg-body --bw-bg-1 --bw-bg-2 --bw-warning --bw-dark-bg --bw-dark-card --bw-dark-fg "
    "--bw-map-stroke --bw-map-hover --bw-map-1 --bw-map-2 --bw-map-3 --bw-map-4 --bw-map-5 "
    "--shadow-sm --shadow-md --shadow-primary --shadow-news-rest --shadow-news-hover --font-body --font-mono"
).split()


def block(css, selector):
    """The body of the first top-level rule whose selector line is exactly `selector`."""
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match, f"no rule {selector}"
    return match.group(1)


def test_every_kit_token_is_defined_in_the_light_root_block():
    root = block(overrides_css(), ':root,\n[data-bs-theme="light"]')
    missing = [name for name in KIT_TOKENS if not re.search(rf"^\s*{re.escape(name)}:", root, re.MULTILINE)]
    assert not missing


def test_the_map_ramp_aliases_the_shipped_contrast_tuned_steps():
    root = block(overrides_css(), ':root,\n[data-bs-theme="light"]')
    for n in range(1, 6):
        assert f"--bw-map-{n}: var(--bw-map-step-{n});" in root


def test_the_dark_theme_lifts_the_grey_text_and_darkens_the_page_ground():
    css = overrides_css()
    dark = block(css, '[data-bs-theme="dark"]')
    assert "--bw-fg-3: #c4d0da;" in dark and "--bw-fg-4: #c4d0da;" in dark
    assert "--bw-bg-body: #07141f;" in dark
    high = block(css, ':root[data-contrast="high"][data-bs-theme="dark"]')
    assert "--bw-fg-3: #c4d0da;" in high
    assert "--bw-map-hover: #6ac1e0;" in css
    assert re.search(r"\.dark-style body \{[^}]*background-color: var\(--bw-bg-body, var\(--bs-body-bg\)\)", css)
    assert re.search(r"\.dark-style \.text-muted \{\s*color: var\(--bw-fg-3\) !important", css)


def test_a_dark_primary_button_is_light_blue_with_dark_text_except_when_disabled():
    css = re.sub(r"\s+", " ", overrides_css())
    enabled = '.dark-style :is(.btn-primary, .sw-btn-next):not(:disabled):not( [aria-disabled="true"] ):not(.disabled) {'
    assert enabled in css
    rule = css[css.index(enabled) :].split("}", 1)[0]
    assert "background-color: #6ac1e0 !important" in rule and "color: #06212f !important" in rule
    assert ":not(.disabled):hover { background-color: #8fd2ea !important" in css


def test_the_home_news_arrows_take_the_hit_target_token():
    assert "--bw-hit-target: 2rem;" in overrides_css()
    home = (PAGES / "home.css").read_text(encoding="utf-8")
    assert re.search(r"\.news-nav \.icon-btn \{\s*width: var\(--bw-hit-target, 2rem\);\s*height: var\(--bw-hit-target, 2rem\);", home)


def test_the_bar_tracks_stay_visible_against_the_card_in_both_themes():
    css = overrides_css()
    assert re.search(r"\.bw-rank-track \{[^}]*color-mix\(in srgb, var\(--bw-fg-2\) 15%, transparent\)", css)
    assert re.search(r'\[data-bs-theme="dark"\] \.bw-rank-track,\s*\[data-bs-theme="dark"\] \.bw-share-bar \{\s*background: rgba\(255, 255, 255, 0\.13\)', css)


def test_the_chart_axis_labels_have_a_12px_floor_in_css_because_apexcharts_writes_them_inline():
    css = re.sub(r"\s+", " ", overrides_css())
    assert ':root[data-min-text="12"] :is( .apexcharts-xaxis-label, .apexcharts-yaxis-label' in css
    assert "font-size: 12px !important" in css


def test_base_html_asks_for_the_12px_floor_on_every_page():
    html = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert re.search(r'<html[^>]*\bdata-min-text="12"', html, re.DOTALL)


def test_the_page_motion_is_off_under_reduced_motion_and_covers_bars_and_revealed_panels():
    css = overrides_css()
    for name in ("bwRise", "bwReveal", "bwRevealRtl"):
        assert f"@keyframes {name}" in css
    # Every rule that starts an animation named in this lane sits inside `prefers-reduced-motion: no-preference`.
    outside = re.sub(r"@media \(prefers-reduced-motion: no-preference\) \{.*?\n\}\n", "", css, flags=re.DOTALL)
    assert not re.search(r"\.bw-panel-enter[^{]*\{[^}]*animation", outside)
    assert not re.search(r"(hc-stack-bar|bw-rank-track)[^{]*\{[^}]*animation: bwReveal", outside)
    motion = css[css.index("@media (prefers-reduced-motion: no-preference) {") :]
    assert ".bw-panel-enter > :not(.row, .modal, .offcanvas, script, style, input)" in motion
    assert ':root[dir="rtl"]' in motion and "animation-name: bwRevealRtl" in motion


def test_the_stacked_bar_and_the_rank_bars_reveal_from_the_start_edge():
    css = overrides_css()
    assert re.search(r"@keyframes bwReveal \{\s*from \{\s*clip-path: inset\(0 100% 0 0\);", css)
    assert re.search(r"@keyframes bwRevealRtl \{\s*from \{\s*clip-path: inset\(0 0 0 100%\);", css)


def test_home_puts_the_timeline_and_the_map_on_one_row_from_2200px_only_when_both_are_shown():
    home = (PAGES / "home.css").read_text(encoding="utf-8")
    wide = home[home.index("@media (min-width: 2200px) {", home.index("Very wide screens (>= 2200px")) :]
    assert ".bw-content:has(> #requests-blocking-async):has(> #requests-map-async) {\n    display: grid;" in wide
    assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in wide
    # Everything else on the page keeps the full row.
    assert re.search(r"\) > \* \{\s*grid-column: 1 / -1;", wide)
    # The three top cards take a third each, and only when all three are on the page.
    # Prettier breaks the selector across lines, so compare with the whitespace collapsed.
    flat = re.sub(r"\s+", " ", wide)
    assert re.search(
        r"\.row:has\(> div > #requests-ips-async\):has\( ?> div > #requests-reasons-async ?\):has\(> div > \.home-status-card\) > div \{ flex: 0 0 auto; width: 33\.33333333%;",
        flat,
    )
    # The ids and the status class the selectors rely on are still in the template.
    html = (TEMPLATES / "home.html").read_text(encoding="utf-8")
    for needle in ('id="requests-blocking-async"', 'id="requests-map-async"', 'id="requests-ips-async"', 'id="requests-reasons-async"', "home-status-card"):
        assert needle in html


def test_the_totp_setup_key_is_drawn_large_and_mono():
    css = overrides_css()
    rule = block(css, "#secret_token_input")
    assert "font-size: 1rem;" in rule and "font-family: var(--font-courier-prime);" in rule and "letter-spacing: 0.06em;" in rule
    assert 'id="secret_token_input"' in (TEMPLATES / "profile.html").read_text(encoding="utf-8")


def test_setup_step_two_already_uses_titled_groups_and_shows_the_setting_key_only_on_plugin_settings():
    html = (TEMPLATES / "setup.html").read_text(encoding="utf-8")
    # Titled groups (a heading and a rule between groups), not one card per group.
    assert html.count('class="sw-group"') >= 2 and 'class="sw-subsec-title"' in html
    step2 = html[html.index('id="navs-steps-2"') : html.index('id="navs-steps-3"')]
    assert "sw-set-card" not in step2 and 'class="card ' not in step2
    # The key line is emitted by sw_head only when the caller passes `key=`: the admin account and overview heads never do.
    for fid in ("username", "email", "password", "overview_username", "overview_email", "overview_password"):
        call = re.search(rf'sw_head\("{fid}"[^)]*\)', html)
        assert call and not re.search(r"(?<![a-z_])key=", call.group(0)), fid
    assert '{%- if key %}<div class="sw-key"' in html
