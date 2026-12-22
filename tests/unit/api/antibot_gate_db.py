"""A fake ``Database`` for the antibot gate tests that keeps the layers apart the way the real one does.

The gate used to read ``get_config(global_only=True)``, whose answer holds the STORED global values: a mock that
returned declared defaults for it could not tell a stored key from a missing one. This fake answers each read from the
same ``live`` rows, so a stored global key is visible exactly where the real database shows it:

* ``get_non_default_settings`` honours ``methods`` (rows ``{"value", "method", "global"}``), ``global_only``,
  ``filtered_settings`` and ``with_setting_drafts``, and copies every inherited global value under each service's
  prefix as a ``global`` row, as the multisite read does;
* ``get_setting_defaults`` is the declared layer alone;
* ``get_config`` answers as the real one does, declared defaults UNDER the stored global values: the routes read it
  for their own checks, and a gate that took its inheritance base from it would see a key the save deletes.
"""

from unittest.mock import Mock

from antibot_settings import ANTIBOT_SETTINGS  # type: ignore

DEFAULTS = {"USE_ANTIBOT": "no", "ANTIBOT_RECAPTCHA_CLASSIC": "yes", "ANTIBOT_RECAPTCHA_SCORE": "0.7", "ANTIBOT_MCAPTCHA_URL": "https://demo.mcaptcha.org"}


def make_db(live, *, drafted=None, templates=None, owners=None):
    """``live``: the stored rows as the flat dict a read returns; ``owners``: ``{key: method}``, ``"ui"`` for the rest."""
    db = Mock()
    live = dict(live)

    def rows(methods=False, global_only=False, filtered_settings=None, with_setting_drafts=False, **_kwargs):
        roster = str(live.get("SERVER_NAME", "")).split()
        prefixes = tuple(f"{service}_" for service in roster)
        out = {}
        for key, value in live.items():
            is_global = not key.startswith(prefixes) if prefixes else True
            if key == "SERVER_NAME" or (is_global and key != "MULTISITE"):
                out[key] = {"value": value, "method": (owners or {}).get(key, "ui"), "global": True}
            else:
                out[key] = {"value": value, "method": (owners or {}).get(key, "ui"), "global": False}
        if not global_only:
            for service in roster:
                for key in [key for key, row in out.items() if row["global"] and key in ANTIBOT_SETTINGS]:
                    out.setdefault(f"{service}_{key}", dict(out[key]))
        if with_setting_drafts:
            out.update({key: {"value": value, "method": "ui", "global": False, "is_draft": True} for key, value in (drafted or {}).items()})
        if global_only:
            out = {key: row for key, row in out.items() if row["global"]}
        if filtered_settings:
            wanted = set(filtered_settings) | ({"SERVER_NAME"} if not global_only else set())
            # The real filter is on the setting id: a service-prefixed key matches by its tail.
            out = {key: row for key, row in out.items() if key in wanted or any(key.endswith(f"_{name}") for name in wanted)}
        return out if methods else {key: row["value"] for key, row in out.items()}

    def set_stored(new):
        """Replace the stored rows (a test that changes what the database holds half way)."""
        live.clear()
        live.update(new)

    db.set_stored = set_stored
    db.get_non_default_settings.side_effect = rows
    db.get_config.side_effect = lambda *_args, **_kwargs: {**DEFAULTS, **rows(global_only=True)}
    db.get_setting_defaults.side_effect = lambda settings: {key: value for key, value in DEFAULTS.items() if key in set(settings)}
    db.get_template_settings.side_effect = lambda template: dict((templates or {}).get(template, {}))
    db.save_config.return_value = set()
    db.unknown_template_layers.return_value = []
    db.is_valid_setting.return_value = (True, "")
    db.get_config_token.return_value = "t"
    db.get_services.return_value = []
    db._methods_are_compatible = lambda *_a: True
    return db
