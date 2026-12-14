"""`localized_duration` words the server's remaining-time texts (Pro "expires in", the bans export
"time left" column) in the UI language; English keeps `get_remain`'s wording untouched."""

import pytest

from app import i18n

THREE_HOURS_43_MINUTES = 3 * 3600 + 43 * 60 + 5


@pytest.fixture
def locale(monkeypatch):
    def _set(value):
        monkeypatch.setattr(i18n, "resolve_locale", lambda: value)

    return _set


def test_english_keeps_the_server_text(locale):
    locale("en")
    assert i18n.localized_duration(THREE_HOURS_43_MINUTES, "3 hours and 43 minutes") == "3 hours and 43 minutes"


@pytest.mark.parametrize(
    ("lang", "expected"),
    [("fr", "3 heures et 43 minutes"), ("de", "3 Stunden und 43 Minuten"), ("pt_BR", "3 horas e 43 minutos")],
)
def test_other_languages_get_cldr_unit_names(locale, lang, expected):
    locale(lang)
    # CLDR puts a no-break space between the number and the unit.
    assert i18n.localized_duration(THREE_HOURS_43_MINUTES, "3 hours and 43 minutes").replace("\xa0", " ") == expected


@pytest.mark.parametrize("lang", ["zh_Hant", "ko"])
def test_a_locale_with_only_the_short_unit_names_still_gets_words(locale, lang):
    locale(lang)
    result = i18n.localized_duration(THREE_HOURS_43_MINUTES, "3 hours and 43 minutes")
    assert "duration-" not in result and result != "3 hours and 43 minutes"


def test_under_a_minute_is_counted_in_seconds(locale):
    locale("fr")
    assert i18n.localized_duration(30, "").replace("\xa0", " ") == "30 secondes"


@pytest.mark.parametrize("seconds", [0, -5, None, "soon"])
def test_a_missing_or_expired_duration_keeps_the_fallback(locale, seconds):
    locale("fr")
    assert i18n.localized_duration(seconds, "Unknown") == "Unknown"
