"""Template writes must run the location guard, a save must refuse an unknown template, and an edit
must read the template's current rows under the lock.

A template's settings are inherited by every service that uses it, so editing one can make a
service claim a path an attached redirect or upstream already serves. Nothing refused that, and the
next configuration apply failed for the whole fleet (``RedirectConflictError`` /
``UpstreamConflictError`` out of the generator). The helpers come from
``test_location_guard_templates.py``, which owns the shared fixtures of the location guard.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import get_ident

import pytest
from db_methods import templates  # type: ignore
from fixtures.seed import add_global_value, add_service, add_service_setting, add_setting, session
from model import Settings  # type: ignore
from sqlalchemy import event
from test_location_guard_templates import (  # type: ignore
    SERVICE,
    _assert_lock_released,
    _attachments,
    _expand_as_generator,
    _pause_after_attach_checks,
    _pause_before_delete,
    _pool,
    _race_writers,
    _redirect,
    _seed,
    _template,
    _use_template,
)

PROXY = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://upstream-server:8080"}
TAKEN = "already serves /taken through an attached resource"


def _steps(settings: dict) -> list:
    return [{"title": "S", "settings": list(settings)}]


def _proxy_at(url: str) -> dict:
    return PROXY | {"REVERSE_PROXY_URL": url}


def _edit(db, template_id: str, settings: dict) -> str:
    return db.update_template(template_id, settings=settings, steps=_steps(settings))


def _template_url(db, template_id: str) -> str:
    return next(item["default"] for item in db.get_template_details(template_id)["settings"] if item["key"] == "REVERSE_PROXY_URL")


def _attach(db, family: str, path: str = "/taken") -> None:
    if family == "redirect":
        assert db.attach_redirect(_redirect(db, from_path=path), SERVICE) == ""
    else:
        assert db.attach_upstream(_pool(db), SERVICE, match_path=path) == ""


@contextmanager
def _count_statements(db):
    seen = []

    def count(_connection, _cursor, statement, *_rest):
        seen.append(statement)

    event.listen(db.sql_engine, "before_cursor_execute", count)
    try:
        yield seen
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", count)


# --- outcome 1: template writes run the location check ---------------------------------------


@pytest.mark.parametrize("family", ["redirect", "upstream"])
@pytest.mark.parametrize("scope", ["service", "global"])
def test_a_template_edit_cannot_claim_a_path_an_attached_resource_serves(db, family, scope):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _use_template(db, "t", service=scope == "service")
    _attach(db, family)

    error = _edit(db, "t", _proxy_at("/taken"))

    assert TAKEN in error and SERVICE in error
    # Nothing was written, the fleet still generates, and a free path is accepted.
    assert _template_url(db, "t") == "/free"
    _expand_as_generator(db)
    assert _edit(db, "t", _proxy_at("/open")) == ""
    assert _template_url(db, "t") == "/open"
    _expand_as_generator(db)
    _assert_lock_released(db)


@pytest.mark.parametrize("family", ["redirect", "upstream"])
def test_a_template_edit_cannot_claim_the_path_of_a_redirect_template_layer_either(db, family):
    """A template's inline redirect is a claim like its proxy: the generator names it ``its own inline redirect``."""
    _seed(db)
    _template(db, "t", {"REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": "/free"})
    _use_template(db, "t")
    _attach(db, family)

    error = _edit(db, "t", {"REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": "/taken"})

    assert "already serves /taken through an attached resource" in error
    _expand_as_generator(db)


def test_a_service_override_that_removes_the_collision_is_accepted(db):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _use_template(db, "t")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/own")
    _attach(db, "redirect")

    assert _edit(db, "t", _proxy_at("/taken")) == ""
    _expand_as_generator(db)


def test_a_service_that_blanks_the_template_host_is_not_refused(db):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _use_template(db, "t")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_HOST", value="")
    _attach(db, "redirect")

    assert _edit(db, "t", _proxy_at("/taken")) == ""
    _expand_as_generator(db)


def test_only_the_winning_layer_of_two_templates_is_checked(db):
    _seed(db)
    _template(db, "base", _proxy_at("/free"))
    _template(db, "later", {"REVERSE_PROXY_URL": "/free-too"})
    _use_template(db, "base later")
    _attach(db, "redirect")

    # `later` wins over `base`, so base moving onto the taken path claims nothing.
    assert _edit(db, "base", _proxy_at("/taken")) == ""
    _expand_as_generator(db)
    # The winning layer moving onto it does.
    assert TAKEN in _edit(db, "later", {"REVERSE_PROXY_URL": "/taken"})
    _expand_as_generator(db)


def test_a_template_no_service_uses_is_not_checked_against_services(db):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _attach(db, "redirect")

    assert _edit(db, "t", _proxy_at("/taken")) == ""
    # Using it later is refused where the save is, not here.
    assert db.create_template("u", name="u", settings=_proxy_at("/taken"), steps=_steps(_proxy_at("/taken"))) == ""


def test_the_default_server_row_does_not_change_the_verdict(db):
    _seed(db)
    assert db.seed_default_server_service() == ""
    _template(db, "t", _proxy_at("/free"))
    _use_template(db, "t", service=False)
    _attach(db, "redirect")

    assert TAKEN in _edit(db, "t", _proxy_at("/taken"))
    assert _edit(db, "t", _proxy_at("/open")) == ""
    _expand_as_generator(db)


@pytest.mark.parametrize("scope", ["service", "global", "default"])
def test_creating_a_template_a_service_already_names_is_checked(db, scope):
    """A ``USE_TEMPLATE`` may name an id that does not exist yet; creating it makes it apply."""
    _seed(db)
    _attach(db, "redirect")
    if scope == "default":
        with session(db) as s:
            s.get(Settings, "USE_TEMPLATE").default = "late"
    else:
        _use_template(db, "late", service=scope == "service")
    settings = _proxy_at("/taken")

    error = db.create_template("late", name="late", settings=settings, steps=_steps(settings))

    assert TAKEN in error
    assert db.get_template_details("late") is None
    _expand_as_generator(db)
    assert db.create_template("late", name="late", settings=_proxy_at("/open"), steps=_steps(_proxy_at("/open"))) == ""
    _expand_as_generator(db)


def test_creating_an_unused_template_on_a_taken_path_is_accepted(db):
    _seed(db)
    _attach(db, "redirect")
    settings = _proxy_at("/taken")

    assert db.create_template("spare", name="spare", settings=settings, steps=_steps(settings)) == ""


@pytest.mark.parametrize("first", ["template", "attach"])
def test_a_template_edit_serializes_with_an_attach_on_a_service_using_it(db, monkeypatch, first):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _use_template(db, "t")
    resource = _redirect(db, from_path="/taken")
    edit = lambda: _edit(db, "t", _proxy_at("/taken"))  # noqa: E731
    attach = lambda: db.attach_redirect(resource, SERVICE)  # noqa: E731

    if first == "template":
        original = templates.DatabaseTemplatesMixin._prepare_template_entities

        def pause(after_preflight):
            def prepared(self, *args, **kwargs):
                result = original(self, *args, **kwargs)
                after_preflight()
                return result

            monkeypatch.setattr(templates.DatabaseTemplatesMixin, "_prepare_template_entities", prepared)

        edit_result, attach_result = _race_writers(db, monkeypatch, edit, attach, pause)
        # The template committed first, so the attach must see its claim and refuse.
        assert edit_result == ""
        assert f"{SERVICE} already serves /taken through its own reverse proxy settings" in attach_result
        assert _attachments(db) == []
    else:
        attach_result, edit_result = _race_writers(db, monkeypatch, attach, edit, _pause_after_attach_checks(monkeypatch))
        # The attach committed first, so the template edit must see it and refuse.
        assert attach_result == ""
        assert TAKEN in edit_result
        assert _attachments(db) == [resource]
        assert _template_url(db, "t") == "/free"
    # Never both: the fleet still generates.
    _expand_as_generator(db)
    _assert_lock_released(db)


# --- outcome 2: a save refuses an unknown template --------------------------------------------


def test_a_global_save_refuses_an_unknown_template(db):
    _seed(db)
    _template(db, "medium", _proxy_at("/"))

    error = db.save_config({"USE_TEMPLATE": "typo"}, "ui", skip_service_management=True)

    assert error == 'Invalid setting USE_TEMPLATE: unknown template "typo" at position 1'
    assert "USE_TEMPLATE" not in db.get_non_default_settings()


def test_a_service_save_names_each_unknown_layer_and_its_position(db):
    _seed(db)
    _template(db, "medium", _proxy_at("/"))
    key = f"{SERVICE}_USE_TEMPLATE"

    error = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, key: "gone medium typo"}, "ui")

    assert error == f'Invalid setting {key}: unknown template "gone" at position 1, unknown template "typo" at position 3'
    assert key not in db.get_non_default_settings()


@pytest.mark.parametrize("value", ["", "medium", "  medium  "])
def test_a_save_accepts_an_empty_or_known_template_list(db, value):
    _seed(db)
    _template(db, "medium", _proxy_at("/"))

    assert isinstance(db.save_config({"USE_TEMPLATE": value}, "ui", skip_service_management=True), set)


def test_a_stored_unknown_template_does_not_block_an_unchanged_resave(db):
    _seed(db)
    add_global_value(db, setting_id="USE_TEMPLATE", value="legacy")

    assert isinstance(db.save_config({"USE_TEMPLATE": "legacy"}, "ui", skip_service_management=True), set)


def test_deleting_a_template_serializes_with_a_save_that_starts_using_it(db, monkeypatch):
    """Delete first: the save must find the template gone and refuse, never reference a ghost."""
    _seed(db)
    _template(db, "medium", _proxy_at("/"))

    delete_result, save_result = _race_writers(
        db,
        monkeypatch,
        lambda: db.delete_template("medium"),
        lambda: db.save_config({"USE_TEMPLATE": "medium"}, "ui", skip_service_management=True),
        _pause_before_delete(monkeypatch),
    )

    assert delete_result == ""
    assert save_result == 'Invalid setting USE_TEMPLATE: unknown template "medium" at position 1'
    assert "USE_TEMPLATE" not in db.get_non_default_settings()
    _assert_lock_released(db)


# --- outcome 3: update_template reads under the lock ------------------------------------------


def test_update_template_reads_the_current_settings_under_the_lock(db, monkeypatch):
    """A name-only edit used to rewrite the settings it read BEFORE it held the lock."""
    _seed(db)
    _template(db, "t", _proxy_at("/a"))
    original = templates.location_write_session
    owner = get_ident()
    ran = []

    def gated(database):
        if get_ident() == owner and not ran:
            # The name-only edit has not locked yet (nor, once fixed, read anything): a second
            # connection edits the settings and commits in the gap.
            ran.append(True)
            with ThreadPoolExecutor(max_workers=1) as executor:
                assert executor.submit(_edit, db, "t", _proxy_at("/b")).result(timeout=10) == ""
        return original(database)

    monkeypatch.setattr(templates, "location_write_session", gated)

    assert db.update_template("t", name="renamed") == ""

    monkeypatch.setattr(templates, "location_write_session", original)
    assert ran
    assert db.get_template_details("t")["name"] == "renamed"
    assert _template_url(db, "t") == "/b"
    _assert_lock_released(db)


# --- outcome 4: no query per service -----------------------------------------------------------


def _serve(db, count: int, start: int = 0) -> None:
    for index in range(start, start + count):
        name = f"s{index}.example.com"
        add_service(db, name)
        add_service_setting(db, service_id=name, setting_id="USE_TEMPLATE", value="t")


def test_a_template_edit_adds_no_query_per_service(db):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _attach(db, "redirect")
    counts = {}
    served = 0
    for services in (5, 50):
        _serve(db, services - served, served)
        served = services
        with _count_statements(db) as seen:
            assert _edit(db, "t", _proxy_at(f"/free-{services}")) == ""
        counts[services] = len(seen)
    print(f"statements for one template edit, by services using it: {counts}")
    assert counts[5] == counts[50]


def test_an_unused_template_edit_and_an_unrelated_save_add_no_queries(db):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _template(db, "spare", _proxy_at("/spare"))
    _attach(db, "redirect")
    counts = {}
    served = 0
    for value in ("yes", "no"):  # the first write of a setting inserts its row: keep that out of the comparison
        assert isinstance(db.save_config({"USE_REVERSE_PROXY": value}, "ui", skip_service_management=True), set)
    for services in (5, 50):
        _serve(db, services - served, served)
        served = services
        with _count_statements(db) as edit:
            assert _edit(db, "spare", _proxy_at(f"/spare-{services}")) == ""
        saves = []
        for value in ("yes", "no"):
            with _count_statements(db) as saved:
                assert isinstance(db.save_config({"USE_REVERSE_PROXY": value}, "ui", skip_service_management=True), set)
            saves.append(len(saved))
            # The unknown-template lookup only runs for a USE_TEMPLATE value.
            assert not any("bw_templates" in statement for statement in saved)
        counts[services] = (len(edit), *saves)
    print(f"statements for an unused template edit and two unrelated saves, by services: {counts}")
    assert counts[5] == counts[50]


# --- unknown template: refused for the UI and the API only -------------------------------------

PERSON_METHODS = ["ui", "api"]
# Where each method value reaches save_config: scheduler = gen/save_config.py (environment, the
# default of --method), autoconf = autoconf/Config.py, wizard = ui/routes/setup.py through
# PUT /global_settings/config, manual and download = the rest of `methods_enum`, reachable only
# through that same PUT (`req.method` is a free string the database enum then constrains).
OTHER_METHODS = ["scheduler", "autoconf", "wizard", "manual", "download"]


@pytest.mark.parametrize("method", PERSON_METHODS)
def test_ui_and_api_saves_refuse_an_unknown_template(db, method):
    _seed(db)

    error = db.save_config({"USE_TEMPLATE": "typo"}, method, skip_service_management=True)

    assert error == 'Invalid setting USE_TEMPLATE: unknown template "typo" at position 1'
    assert "USE_TEMPLATE" not in db.get_non_default_settings()


@pytest.mark.parametrize("method", OTHER_METHODS)
def test_every_other_method_still_accepts_an_unknown_template(db, method):
    """A template an external plugin ships may be named in the environment before the plugin is installed."""
    _seed(db, multisite=None)

    assert isinstance(db.save_config({"USE_TEMPLATE": "from-a-plugin-not-installed-yet"}, method, skip_service_management=True), set)
    assert db.get_non_default_settings()["USE_TEMPLATE"] == "from-a-plugin-not-installed-yet"


@pytest.mark.parametrize("method", ["scheduler", "autoconf"])
def test_a_service_level_unknown_template_from_the_environment_is_accepted(db, method):
    _seed(db, multisite=None)
    key = f"{SERVICE}_USE_TEMPLATE"

    assert isinstance(db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, key: "from-a-plugin"}, method), set)
    assert db.get_non_default_settings()[key] == "from-a-plugin"


# --- template writes refuse an inline-versus-inline collision ----------------------------------

FAMILIES = {
    "proxy": lambda path: {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://upstream-server:8080", "REVERSE_PROXY_URL": path},
    "grpc": lambda path: {"USE_GRPC": "yes", "GRPC_HOST": "grpc://upstream-server:50051", "GRPC_URL": path},
    "redirect": lambda path: {"REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": path},
}
OTHER_SERVICE = "app2.example.com"


def _seed_inline(db, *, multisite: str | None = "yes") -> None:
    _seed(db, multisite=multisite)
    add_setting(db, "USE_GRPC", context="multisite", type="check", regex="^(yes|no)$", default="no")


def _inline(db, family: str, path: str = "/", service: str = SERVICE) -> None:
    for key, value in FAMILIES[family](path).items():
        add_service_setting(db, service_id=service, setting_id=key, value=value)


def _family_edit(db, template_id: str, family: str, path: str) -> str:
    return _edit(db, template_id, FAMILIES[family](path))


@pytest.mark.parametrize("scope", ["service", "global"])
@pytest.mark.parametrize(
    "inline,template",
    [(a, b) for a in FAMILIES for b in FAMILIES if a != b],
    ids=lambda value: value,
)
def test_a_template_edit_cannot_collide_with_the_inline_settings_of_a_service_using_it(db, inline, template, scope):
    _seed_inline(db)
    _inline(db, inline)
    _template(db, "t", FAMILIES[template]("/free"))
    _use_template(db, "t", service=scope == "service")

    error = _family_edit(db, "t", template, "/")

    if {inline, template} == {"proxy", "grpc"}:
        # Both proxy a path: the template's slot gives way to the location the service declares, so nothing collides.
        assert error == ""
        host = "REVERSE_PROXY_HOST" if template == "proxy" else "GRPC_HOST"
        assert db.get_config()[f"{SERVICE}_{host}"] == ""
        _assert_lock_released(db)
        return
    assert error.startswith("Cannot save these settings: ")
    assert f"{SERVICE} would serve / " in error
    assert (
        next(item["default"] for item in db.get_template_details("t")["settings"] if item["setting_id"] in ("REVERSE_PROXY_URL", "GRPC_URL", "REDIRECT_FROM"))
        == "/free"
    )
    assert _family_edit(db, "t", template, "/open") == ""
    _assert_lock_released(db)


@pytest.mark.parametrize("family", list(FAMILIES))
def test_creating_a_template_a_service_names_is_checked_against_its_inline_settings(db, family):
    _seed_inline(db)
    _inline(db, "redirect" if family != "redirect" else "proxy")
    _use_template(db, "late")

    error = db.create_template("late", name="late", settings=FAMILIES[family]("/"), steps=_steps(FAMILIES[family]("/")))

    assert SERVICE in error and "would serve /" in error
    assert db.get_template_details("late") is None
    assert db.create_template("late", name="late", settings=FAMILIES[family]("/open"), steps=_steps(FAMILIES[family]("/open"))) == ""


def test_the_refusal_names_the_service_and_the_path(db):
    _seed_inline(db)
    _inline(db, "proxy", "/api")
    _template(db, "t", FAMILIES["redirect"]("/free"))
    _use_template(db, "t")

    assert _family_edit(db, "t", "redirect", "/api") == (
        f"Cannot save these settings: {SERVICE} would serve /api through both its reverse proxy and its redirect settings, "
        "and NGINX refuses two locations with the same URI. Give one of them a different path, or clear it."
    )


def test_an_anchored_path_and_its_tilde_spelling_are_one_location(db):
    """Same normalisation as the render-time mirror: `^/api` and `~ ^/api` collide."""
    _seed_inline(db)
    _inline(db, "redirect", "~ ^/api")
    _template(db, "t", FAMILIES["proxy"]("/free"))
    _use_template(db, "t")

    assert "would serve ~ ^/api " in _family_edit(db, "t", "proxy", "^/api")
    # A different regex is a different location.
    assert _family_edit(db, "t", "proxy", "^/other") == ""


def test_a_service_override_that_removes_an_inline_collision_is_accepted(db):
    _seed_inline(db)
    _inline(db, "redirect")
    _template(db, "t", FAMILIES["proxy"]("/free"))
    _use_template(db, "t")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/own")

    assert _family_edit(db, "t", "proxy", "/") == ""


def test_a_service_that_switches_the_template_family_off_is_accepted(db):
    _seed_inline(db)
    _inline(db, "redirect")
    _template(db, "t", FAMILIES["proxy"]("/free"))
    _use_template(db, "t")
    add_service_setting(db, service_id=SERVICE, setting_id="USE_REVERSE_PROXY", value="no")

    assert _family_edit(db, "t", "proxy", "/") == ""


def test_an_existing_collision_blocks_an_edit_that_leaves_it_and_not_one_that_removes_it(db):
    _seed_inline(db)
    _template(db, "t", FAMILIES["proxy"]("/"))
    _use_template(db, "t")
    _inline(db, "redirect")  # written past the guard: a dormant collision

    # Same behaviour as save_config: the edit leaves the collision in place.
    assert "would serve /" in _edit(db, "t", FAMILIES["proxy"]("/") | {"REVERSE_PROXY_HOST": "http://elsewhere:9000"})
    assert _family_edit(db, "t", "proxy", "/moved") == ""


def test_a_dormant_collision_of_a_service_that_does_not_use_the_template_is_not_blamed_on_the_edit(db):
    _seed_inline(db)
    add_service(db, OTHER_SERVICE)
    # SERVICE collides on its own, through template "other"; OTHER_SERVICE collides with nothing.
    _template(db, "other", FAMILIES["proxy"]("/"))
    add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value="other")
    _inline(db, "redirect")
    _template(db, "t", FAMILIES["proxy"]("/free"))
    add_service_setting(db, service_id=OTHER_SERVICE, setting_id="USE_TEMPLATE", value="t")

    assert _family_edit(db, "t", "proxy", "/moved") == ""


def test_a_dormant_collision_of_a_service_with_no_template_is_not_blamed_on_the_edit(db):
    _seed_inline(db)
    add_service(db, OTHER_SERVICE)
    _inline(db, "redirect")
    _inline(db, "proxy")  # SERVICE collides with itself, no template involved
    _template(db, "t", FAMILIES["proxy"]("/free"))
    add_service_setting(db, service_id=OTHER_SERVICE, setting_id="USE_TEMPLATE", value="t")

    assert _family_edit(db, "t", "proxy", "/moved") == ""


def test_a_service_that_uses_the_template_in_a_list_is_checked(db):
    _seed_inline(db)
    _inline(db, "redirect")
    _template(db, "base", FAMILIES["grpc"]("/free"))
    _template(db, "t", FAMILIES["proxy"]("/free"))
    _use_template(db, "base t")

    assert "would serve /" in _family_edit(db, "t", "proxy", "/")


def test_the_default_server_row_is_not_what_collides(db):
    _seed_inline(db)
    assert db.seed_default_server_service() == ""
    _template(db, "t", FAMILIES["proxy"]("/free"))
    _use_template(db, "t", service=False)

    # No service claims anything inline: a global template alone, default-server included, is fine.
    assert _family_edit(db, "t", "proxy", "/") == ""
    _inline(db, "redirect")
    error = _family_edit(db, "t", "proxy", "/")
    assert SERVICE in error and "default-server" not in error
    assert _family_edit(db, "t", "proxy", "/open") == ""


def test_a_template_no_service_uses_is_not_checked_against_inline_settings(db):
    _seed_inline(db)
    _inline(db, "redirect")
    _template(db, "t", FAMILIES["proxy"]("/free"))

    assert _family_edit(db, "t", "proxy", "/") == ""
    settings = FAMILIES["proxy"]("/")
    assert db.create_template("spare", name="spare", settings=settings, steps=_steps(settings)) == ""


def test_a_single_site_install_is_checked_too(db):
    _seed_inline(db, multisite="no")
    _template(db, "t", FAMILIES["proxy"]("/free"))
    add_global_value(db, setting_id="SERVER_NAME", value=SERVICE)
    add_global_value(db, setting_id="USE_TEMPLATE", value="t")
    for key, value in FAMILIES["redirect"]("/").items():
        add_global_value(db, setting_id=key, value=value)

    assert "would serve /" in _family_edit(db, "t", "proxy", "/")
    assert _family_edit(db, "t", "proxy", "/open") == ""


def test_the_inline_check_adds_no_query_per_service(db):
    _seed_inline(db)
    _template(db, "t", FAMILIES["proxy"]("/free"))
    counts = {}
    served = 0
    for services in (5, 50):
        for index in range(served, services):
            name = f"s{index}.example.com"
            add_service(db, name)
            add_service_setting(db, service_id=name, setting_id="USE_TEMPLATE", value="t")
            _inline(db, "redirect", "/redirected", service=name)
        served = services
        with _count_statements(db) as seen:
            assert _family_edit(db, "t", "proxy", f"/free-{services}") == ""
        counts[services] = len(seen)
    print(f"statements for one template edit with no attached resource, by services using it: {counts}")
    assert counts[5] == counts[50]
