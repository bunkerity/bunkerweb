// The "Time left" of a ban, written in the language of the page.
//
// The server (`get_remain`) builds the text in English and sends the remaining seconds beside it;
// the browser knows every language the UI offers, so the words come from Intl instead of a catalog
// that would need a key per unit and plural form. English keeps the server's text unchanged.
window.BWBansTimeLeft = (function () {
  // The server counts a year as 365 days and a month as 30, the same way.
  const UNITS = [
    ["year", 365 * 86400],
    ["month", 30 * 86400],
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];

  const pageLanguage = () =>
    (document.documentElement && document.documentElement.lang) || "en";

  const unitText = (language, unit, value) =>
    new Intl.NumberFormat(language, {
      style: "unit",
      unit,
      unitDisplay: "long",
    }).format(value);

  // `row` is a /bans/fetch row: `time_left` (server text), `remaining` (seconds), `permanent`.
  function text(row, language) {
    const fallback = row.time_left;
    const seconds = row.remaining;
    if (row.permanent === true || typeof seconds !== "number" || !(seconds > 0))
      return fallback;
    const lang = language || pageLanguage();
    if (/^en(-|_|$)/i.test(lang)) return fallback;
    try {
      let left = Math.floor(seconds);
      const parts = [];
      for (const [unit, size] of UNITS) {
        const count = Math.floor(left / size);
        left -= count * size;
        if (count > 0) parts.push(unitText(lang, unit, count));
      }
      // Under a minute, as the server says "less than a minute": the seconds themselves.
      if (!parts.length)
        parts.push(unitText(lang, "second", Math.floor(seconds)));
      return new Intl.ListFormat(lang, {
        style: "long",
        type: "conjunction",
      }).format(parts);
    } catch (e) {
      return fallback; // an engine without the language or without Intl.ListFormat
    }
  }

  return { text };
})();
