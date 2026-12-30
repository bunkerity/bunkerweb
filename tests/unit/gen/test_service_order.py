"""``SERVER_NAME`` is rebuilt from the service rows: editing one must not move it, or the change needs a reload."""

A, B, C = "a.example.test", "b.example.test", "c.example.test"


def _save(db, config, method):
    saved = db.save_config(config, method, changed=True)
    assert not isinstance(saved, str), saved


def _names(db):
    # (the generator's view, the full view)
    return db.get_non_default_settings()["SERVER_NAME"], db.get_config()["SERVER_NAME"]


def test_editing_a_service_keeps_the_service_order(render_database):
    config = {"MULTISITE": "yes", "SERVER_NAME": f"{B} {A} {C}", **{f"{name}_SERVER_NAME": name for name in (B, A, C)}}
    _save(render_database, config, "ui")
    before = _names(render_database)
    assert set(before[0].split()) >= {A, B, C}

    # PostgreSQL returns the row it updated last.
    for name in (B, A, C):
        config[f"{name}_USE_REVERSE_PROXY"] = "yes"
        _save(render_database, config, "ui")
        assert _names(render_database) == before


def test_service_aliases_keep_their_stored_order(render_database):
    aliases = " ".join(f"alias{number}.example.test" for number in range(8))
    _save(render_database, {"MULTISITE": "yes", "SERVER_NAME": A, f"{A}_SERVER_NAME": aliases}, "ui")

    # The id is put first; the rest must not depend on the process's hash seed.
    assert render_database.get_non_default_settings()[f"{A}_SERVER_NAME"] == f"{A} {aliases}"
