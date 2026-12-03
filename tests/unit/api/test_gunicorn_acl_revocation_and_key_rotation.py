"""The API's gunicorn startup hook revokes what the ACL bootstrap file revokes and honours rotated Biscuit keys.

Two findings of the 2026-12-01 bug hunt (quality target Q9: a permission that was removed must stop working):

* ``API_ACL_BOOTSTRAP_FILE`` was add-only: ``"config_update": false`` never revoked a stored grant, so after a
  restart a fresh token of that user still passed the route the grant covered. An existing admin whose entry says
  ``"admin": false`` kept its admin flag too.
* ``BISCUIT_PRIVATE_KEY`` / ``BISCUIT_PUBLIC_KEY`` were only read when no key files existed, so rotating the keys after
  a compromise changed nothing: tokens of the old key kept verifying.

The real hook runs against a real database and real ``biscuit_auth`` keys; only the container paths are moved into
``tmp_path`` and the imports that do not matter here are stubbed.
"""

import json
import os
import runpy
import stat
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from bcrypt import checkpw, gensalt, hashpw
from biscuit_auth import Biscuit, BiscuitBuilder, KeyPair, PrivateKey, PublicKey

ROOT = Path(__file__).resolve().parents[3]

ADMIN_PASSWORD = "0ld-P@ssw0rd!"
USER_PASSWORD = "Us3r-P@ssw0rd!"


def _pair():
    """A fresh key pair as the two hex strings the API stores."""
    pair = KeyPair()
    return repr(pair.public_key), repr(pair.private_key)


class _Hook:
    def __init__(self, namespace, db, tmp_path, logger):
        self.on_starting = namespace["on_starting"]
        self.scope = namespace["on_starting"].__globals__
        self.db = db
        self.tmp_path = tmp_path
        self.logger = logger
        self.public = tmp_path / "public"
        self.private = tmp_path / "private"
        self.bootstrap = tmp_path / "bootstrap.json"

    def start(self):
        self.on_starting(MagicMock())

    def write_bootstrap(self, data):
        self.bootstrap.write_text(json.dumps(data), encoding="utf-8")

    def keys(self):
        return self.public.read_text(encoding="utf-8"), self.private.read_text(encoding="utf-8")

    def critical(self):
        return " | ".join(str(call.args[0]) for call in self.logger.critical.call_args_list)


@pytest.fixture
def hook(monkeypatch, tmp_path, api_db):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    for name in ("app.models.api_database", "app.utils", "app", "app.models"):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    logger_module = MagicMock()
    logger_module.log_types = {}
    logger = MagicMock()
    logger_module.getLogger.return_value = logger
    monkeypatch.setitem(sys.modules, "logger", logger_module)
    for name in (
        "API_USERNAME",
        "API_PASSWORD",
        "OVERRIDE_API_CREDS",
        "DEBUG",
        "API_ACL_BOOTSTRAP_FILE",
        "BISCUIT_PUBLIC_KEY",
        "BISCUIT_PRIVATE_KEY",
        "API_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("API_ACL_BOOTSTRAP_FILE", (tmp_path / "bootstrap.json").as_posix())

    namespace = runpy.run_path(str(ROOT / "src" / "api" / "utils" / "gunicorn.conf.py"))
    scope = namespace["on_starting"].__globals__

    for name in ("TMP_DIR", "TMP_UI_DIR", "RUN_DIR", "LIB_DIR", "API_WORKER_TMP_DIR"):
        scope[name] = tmp_path / name
    scope["worker_tmp_dir"] = (tmp_path / "API_WORKER_TMP_DIR").as_posix()
    scope["SHM_TMP_DIR"] = tmp_path / "shm"
    scope["API_ACL_FILE"] = tmp_path / "api_acl.json"
    scope["BISCUIT_PUBLIC_KEY_FILE"] = tmp_path / "public"
    scope["BISCUIT_PRIVATE_KEY_FILE"] = tmp_path / "private"
    scope["BISCUIT_PUBLIC_KEY_HASH_FILE"] = tmp_path / "public.hash"
    scope["BISCUIT_PRIVATE_KEY_HASH_FILE"] = tmp_path / "private.hash"
    scope["handle_docker_secrets"] = lambda: {}
    scope["APIDatabase"] = lambda *args, **kwargs: api_db
    scope["gen_password_hash"] = lambda password: hashpw(password.encode("utf-8"), gensalt(4))
    scope["check_password"] = lambda password, hashed: checkpw(password.encode("utf-8"), hashed)
    scope["password_exceeds_bcrypt_limit"] = lambda password: False
    scope["USER_PASSWORD_RX"] = MagicMock(match=lambda password: True)

    monkeypatch.setattr(api_db, "get_metadata", lambda: {"is_initialized": True})  # the hook waits for the scheduler to initialise it
    assert api_db.create_api_user("admin", hashpw(ADMIN_PASSWORD.encode("utf-8"), gensalt(4)), admin=True) == ""
    return _Hook(namespace, api_db, tmp_path, logger)


def _can(db, user, permission, resource_type, resource_id=None):
    return db.check_api_permission(user, permission, resource_type=resource_type, resource_id=resource_id)


def _rows(db, user):
    return len(db.get_api_permissions(user, include_denied=True))


def _user(permissions=None, **extra):
    return {"password": USER_PASSWORD, "permissions": permissions or {}, **extra}


def _ci(permissions, **extra):
    return {"users": {"ci": _user(permissions, **extra)}}


# --------------------------------------------------------------------------- ACL bootstrap


def test_a_grant_stated_false_is_revoked_at_start(hook):
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True, "config_update": True}}}))
    hook.start()
    assert _can(hook.db, "ci", "config_update", "configs")

    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True, "config_update": False}}}))
    hook.start()

    assert not _can(hook.db, "ci", "config_update", "configs"), "the revoked grant must stop working"
    assert _can(hook.db, "ci", "config_read", "configs"), "the grant stated true stays"


def test_a_grant_scoped_to_a_resource_id_is_revoked_without_touching_the_global_one(hook):
    hook.write_bootstrap(_ci({"services": {"*": {"service_read": True}, "app1": {"service_read": True}, "app2": {"service_read": True}}}))
    hook.start()

    hook.write_bootstrap(_ci({"services": {"*": {"service_read": True}, "app1": {"service_read": False}, "app2": {"service_read": True}}}))
    hook.start()

    rows = hook.db.get_api_permissions("ci", as_dict=True)
    assert rows["services"]["*"] == {"service_read": True}
    assert "app1" not in rows["services"], "the scoped grant is gone"
    assert rows["services"]["app2"] == {"service_read": True}


@pytest.mark.parametrize("global_key", ["*", ""])  # a JSON object key cannot be null
def test_every_spelling_of_a_global_scope_is_revoked(hook, global_key):
    hook.write_bootstrap(_ci({"global_config": {"*": {"global_config_read": True}}}))
    hook.start()
    assert _can(hook.db, "ci", "global_config_read", "global_config")

    hook.write_bootstrap(_ci({"global_config": {global_key: {"global_config_read": False}}}))
    hook.start()

    assert not _can(hook.db, "ci", "global_config_read", "global_config")


def test_the_list_form_revokes_too(hook):
    grant = {"permission": "config_update", "resource_type": "configs", "resource_id": None}
    hook.write_bootstrap(_ci([grant, {"permission": "service_read", "resource_type": "services", "resource_id": "app1"}]))
    hook.start()
    assert _can(hook.db, "ci", "config_update", "configs")
    assert _can(hook.db, "ci", "service_read", "services", "app1")

    hook.write_bootstrap(
        _ci([{**grant, "granted": False}, {"permission": "service_read", "resource_type": "services", "resource_id": "app1", "granted": False}])
    )
    hook.start()

    assert not _can(hook.db, "ci", "config_update", "configs")
    assert not _can(hook.db, "ci", "service_read", "services", "app1")


def test_a_permission_absent_from_the_file_stays_untouched(hook):
    """The docs present the file as grants to add ("Bootstrap non-admin users and grants"), not as the full state."""
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True, "config_update": True}}}))
    hook.start()
    assert hook.db.grant_api_permission("ci", "service_read", resource_type="services") == ""  # granted through the API

    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True}}}))  # config_update removed, not set to false
    hook.start()

    assert _can(hook.db, "ci", "config_update", "configs"), "absent is not false"
    assert _can(hook.db, "ci", "service_read", "services"), "a grant made through the API is not the file's to remove"


def test_a_user_the_file_does_not_mention_keeps_every_grant(hook):
    assert hook.db.create_api_user("other", hashpw(b"x", gensalt(4))) == ""
    assert hook.db.grant_api_permission("other", "config_update", resource_type="configs") == ""
    hook.write_bootstrap(_ci({"configs": {"*": {"config_update": True}}}))
    hook.start()

    hook.write_bootstrap(_ci({"configs": {"*": {"config_update": False}}}))
    hook.start()

    assert not _can(hook.db, "ci", "config_update", "configs")
    assert _can(hook.db, "other", "config_update", "configs")


def test_revoking_is_idempotent_and_adds_no_row_for_a_grant_never_made(hook):
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True, "config_update": False}}}))
    hook.start()
    first = _rows(hook.db, "ci")
    assert first == 1, "a false for a grant that never existed must not create a row"

    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": False}}}))
    hook.start()
    hook.start()

    assert not _can(hook.db, "ci", "config_read", "configs")
    assert _rows(hook.db, "ci") == 1, "two more restarts add no row"


def test_a_grant_can_come_back_after_a_revocation(hook):
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True}}}))
    hook.start()
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": False}}}))
    hook.start()
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True}}}))
    hook.start()

    assert _can(hook.db, "ci", "config_read", "configs")


def test_a_user_who_lost_every_grant_still_exists_and_keeps_its_password(hook):
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": True}}}))
    hook.start()
    hook.write_bootstrap(_ci({"configs": {"*": {"config_read": False}}}))
    hook.start()

    user = hook.db.get_api_user(username="ci", as_dict=True)
    assert user is not None
    assert user["admin"] is False
    assert checkpw(USER_PASSWORD.encode("utf-8"), user["password"])
    assert hook.db.get_api_permissions("ci") == []


def test_an_invalid_permission_name_stated_false_is_logged_and_does_not_stop_the_rest(hook):
    hook.write_bootstrap(_ci({"configs": {"*": {"not_a_permission": False, "config_read": True}}}))
    hook.start()

    assert _can(hook.db, "ci", "config_read", "configs")


def test_an_existing_admin_stated_admin_false_is_demoted(hook):
    hook.start()  # a first start generates the Biscuit keys; the start-up safety check only counts keys it loaded from files or the environment
    hook.write_bootstrap({"users": {"admin": {"admin": False}}})
    hook.start()

    user = hook.db.get_api_user(username="admin", as_dict=True)
    assert user["admin"] is False
    assert not _can(hook.db, "admin", "config_read", "configs"), "a demoted admin gets no implicit grant"
    assert checkpw(ADMIN_PASSWORD.encode("utf-8"), user["password"]), "demotion leaves the credential alone"

    hook.start()  # a second start with the same file changes nothing
    assert hook.db.get_api_user(username="admin", as_dict=True)["admin"] is False


def test_an_admin_whose_entry_has_no_admin_key_is_not_demoted(hook):
    hook.write_bootstrap({"users": {"admin": {"permissions": {"configs": {"*": {"config_read": True}}}}}})
    hook.start()

    assert hook.db.get_api_user(username="admin", as_dict=True)["admin"] is True


def test_admin_true_in_the_file_never_promotes_an_existing_user(hook):
    hook.write_bootstrap(_ci({}, admin=False))
    hook.start()
    hook.write_bootstrap(_ci({}, admin=True))
    hook.start()

    assert hook.db.get_api_user(username="ci", as_dict=True)["admin"] is False


# A permission value that is not a JSON boolean neither grants nor revokes: it is skipped with one warning.
NON_BOOLEAN_VALUES = [0, None, [], "false", "flase", "no", 1, "true"]  # codespell:ignore flase
GRANT = {"permission": "config_update", "resource_type": "configs", "resource_id": None}


def _warnings(hook):
    return [str(call.args[0]) for call in hook.logger.warning.call_args_list]


def _ignored(hook):
    return [message for message in _warnings(hook) if "expected true or false" in message]


def _permission_entry(form, value):
    if form == "dict":
        return _ci({"configs": {"*": {"config_update": value}}})
    return _ci([{**GRANT, "granted": value}])


@pytest.mark.parametrize("form", ["dict", "list"])
@pytest.mark.parametrize("value", NON_BOOLEAN_VALUES, ids=repr)
def test_a_non_boolean_value_leaves_a_stored_grant_alone_and_is_warned_about(hook, form, value):
    hook.write_bootstrap(_permission_entry(form, True))
    hook.start()
    assert _can(hook.db, "ci", "config_update", "configs")
    hook.logger.reset_mock()

    hook.write_bootstrap(_permission_entry(form, value))
    hook.start()

    assert _can(hook.db, "ci", "config_update", "configs"), "only false revokes"
    assert _rows(hook.db, "ci") == 1
    [message] = _ignored(hook)
    for part in ("ci", "config_update", "configs", repr(value)):
        assert part in message


@pytest.mark.parametrize("form", ["dict", "list"])
@pytest.mark.parametrize("value", NON_BOOLEAN_VALUES, ids=repr)
def test_a_non_boolean_value_never_grants(hook, form, value):
    hook.write_bootstrap(_permission_entry(form, value))
    hook.start()

    assert not _can(hook.db, "ci", "config_update", "configs"), "only true grants"
    assert _rows(hook.db, "ci") == 0
    assert len(_ignored(hook)) == 1


@pytest.mark.parametrize("form", ["dict", "list"])
def test_true_and_false_are_not_warned_about(hook, form):
    hook.write_bootstrap(_permission_entry(form, True))
    hook.start()
    hook.write_bootstrap(_permission_entry(form, False))
    hook.start()

    assert not _can(hook.db, "ci", "config_update", "configs")
    assert _ignored(hook) == []


def test_a_list_entry_without_a_granted_key_still_grants(hook):
    hook.write_bootstrap(_ci([GRANT]))
    hook.start()

    assert _can(hook.db, "ci", "config_update", "configs")
    assert _ignored(hook) == []


@pytest.mark.parametrize("value", [0, None, [], "false", "no", 1, "true"], ids=repr)
def test_a_non_boolean_admin_value_changes_nothing_and_is_warned_about(hook, value):
    hook.start()  # generates the Biscuit keys, so that the start-up safety check passes whatever the file says
    hook.logger.reset_mock()
    hook.write_bootstrap({"users": {"admin": {"admin": value}}})

    hook.start()

    assert hook.db.get_api_user(username="admin", as_dict=True)["admin"] is True
    [message] = _ignored(hook)
    for part in ("admin", repr(value)):
        assert part in message


def test_a_demotion_that_leaves_no_admin_says_so(hook):
    hook.start()
    hook.logger.reset_mock()
    hook.write_bootstrap({"users": {"admin": {"admin": False}}})

    hook.start()

    assert hook.db.get_api_user() is None
    [message] = [message for message in _warnings(hook) if "no admin" in message.lower()]
    assert "admin" in message and '"admin": true' in message and "promote" in message


def test_no_warning_while_an_admin_remains(hook):
    hook.write_bootstrap({"users": {"ci": _user({}, admin=False)}})
    hook.start()

    assert hook.db.get_api_user(as_dict=True)["username"] == "admin"
    assert [message for message in _warnings(hook) if "no admin" in message.lower()] == []


# The global scope has three stored spellings: resource_id NULL (dict form), "*" and "" (list form, stored as written).
# The token route maps all three to "*" (`rid = row.resource_id or "*"`), so a `false` has to revoke every one of them.
GLOBAL_SPELLINGS = [None, "*", ""]
SERVICE_READ = {"permission": "service_read", "resource_type": "services"}


def _stored_row(hook, resource_id, permission="service_read", resource_type="services"):
    """Insert the row the way each form (or the 1.6.18 code) stores it."""
    hook.write_bootstrap(_ci({}))
    hook.start()  # creates the user
    assert hook.db.grant_api_permission("ci", permission, resource_type=resource_type, resource_id=resource_id, granted=True) == ""


def _token_permissions(db, user):
    """What the token route reads: the granted rows only, with the global scope mapped to "*"."""
    return sorted((row.resource_type, row.resource_id or "*", row.permission) for row in db.get_api_permissions(username=user))


@pytest.mark.parametrize("stored", GLOBAL_SPELLINGS, ids=repr)
@pytest.mark.parametrize("key", ["*", ""], ids=repr)
def test_a_global_false_in_the_dict_form_revokes_every_stored_spelling(hook, stored, key):
    _stored_row(hook, stored)
    assert _token_permissions(hook.db, "ci") == [("services", "*", "service_read")]

    hook.write_bootstrap(_ci({"services": {key: {"service_read": False}}}))
    hook.start()

    assert _token_permissions(hook.db, "ci") == [], "a token issued now must not carry the permission"


@pytest.mark.parametrize("stored", GLOBAL_SPELLINGS, ids=repr)
@pytest.mark.parametrize("written", GLOBAL_SPELLINGS, ids=repr)
def test_a_global_false_in_the_list_form_revokes_every_stored_spelling(hook, stored, written):
    _stored_row(hook, stored)

    hook.write_bootstrap(_ci([{**SERVICE_READ, "resource_id": written, "granted": False}]))
    hook.start()

    assert _token_permissions(hook.db, "ci") == []


def test_a_global_false_revokes_the_three_spellings_stored_together(hook):
    _stored_row(hook, None)
    for spelling in ("*", ""):
        assert hook.db.grant_api_permission("ci", "service_read", resource_type="services", resource_id=spelling) == ""
    assert len(_token_permissions(hook.db, "ci")) == 3

    hook.write_bootstrap(_ci({"services": {"*": {"service_read": False}}}))
    hook.start()

    assert _token_permissions(hook.db, "ci") == []


def test_a_global_false_leaves_a_scoped_grant_and_another_permission_alone(hook):
    _stored_row(hook, "*")
    assert hook.db.grant_api_permission("ci", "service_read", resource_type="services", resource_id="app1") == ""
    assert hook.db.grant_api_permission("ci", "service_create", resource_type="services", resource_id="*") == ""

    hook.write_bootstrap(_ci([{**SERVICE_READ, "resource_id": None, "granted": False}]))
    hook.start()

    assert _token_permissions(hook.db, "ci") == [("services", "*", "service_create"), ("services", "app1", "service_read")]


@pytest.mark.parametrize("grant_form", ["dict", "list"])
@pytest.mark.parametrize("revoke_form", ["dict", "list"])
def test_a_global_true_after_a_revocation_of_another_spelling_ends_granted_and_a_later_false_revokes_all(hook, grant_form, revoke_form):
    def entry(form, value, spelling):
        if form == "dict":
            return _ci({"services": {spelling or "*": {"service_read": value}}})
        return _ci([{**SERVICE_READ, "resource_id": spelling, "granted": value}])

    hook.write_bootstrap(entry("list", True, "*"))
    hook.start()
    hook.write_bootstrap(entry(revoke_form, False, ""))  # revokes the "*" row
    hook.start()
    assert _token_permissions(hook.db, "ci") == []

    hook.write_bootstrap(entry(grant_form, True, ""))
    hook.start()
    assert _token_permissions(hook.db, "ci") == [("services", "*", "service_read")], "the grant wins over the revoked row of another spelling"

    hook.write_bootstrap(entry(revoke_form, False, None))
    hook.start()
    assert _token_permissions(hook.db, "ci") == [], "no spelling is left granted"


def test_a_scoped_resource_id_is_revoked_only_as_written(hook, db_engine):
    """Reported, not changed: the resource id of a scoped grant is compared as the engine compares text.

    SQLite and PostgreSQL compare case-sensitively, so another case is another resource id. MariaDB and MySQL compare
    `resource_id` with a case-insensitive collation, so a `false` on `app1` also revokes the grant stored for `App1`.
    """
    _stored_row(hook, "App1")

    hook.write_bootstrap(_ci({"services": {"app1": {"service_read": False}}}))
    hook.start()
    if db_engine in ("mariadb", "mysql"):
        assert _token_permissions(hook.db, "ci") == [], "the engine's collation reads app1 and App1 as one resource id"
    else:
        assert _token_permissions(hook.db, "ci") == [("services", "App1", "service_read")], "another case is another resource id"

    hook.write_bootstrap(_ci({"services": {"App1": {"service_read": False}}}))
    hook.start()
    assert _token_permissions(hook.db, "ci") == []


# The warning for an ignored value says what is stored now, since 1.6.18 read `"false"` as true.


def test_the_warning_says_a_stored_grant_is_still_held(hook):
    hook.write_bootstrap(_permission_entry("dict", True))
    hook.start()
    hook.logger.reset_mock()

    hook.write_bootstrap(_permission_entry("dict", "false"))
    hook.start()

    [message] = _ignored(hook)
    assert "ci currently holds this permission" in message
    assert "JSON true or false" in message


def test_the_warning_says_a_global_grant_stored_as_a_star_is_still_held(hook):
    _stored_row(hook, "*", "config_update", "configs")
    hook.logger.reset_mock()

    hook.write_bootstrap(_permission_entry("dict", "false"))
    hook.start()

    [message] = _ignored(hook)
    assert "ci currently holds this permission" in message


def test_the_warning_says_no_grant_is_stored(hook):
    hook.write_bootstrap(_permission_entry("list", "false"))
    hook.start()

    [message] = _ignored(hook)
    assert "ci does not hold this permission" in message
    assert "JSON true or false" in message


def test_the_warning_says_the_stored_state_could_not_be_read(hook, monkeypatch):
    hook.write_bootstrap(_permission_entry("dict", True))
    hook.start()
    hook.logger.reset_mock()
    monkeypatch.setattr(hook.db, "get_api_permissions", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("database unavailable")))

    hook.write_bootstrap(_permission_entry("dict", "false"))
    hook.start()

    [message] = _ignored(hook)
    assert "could not be read" in message
    assert "does not hold" not in message
    assert "JSON true or false" in message


def test_the_warning_does_not_count_a_revoked_row_as_held(hook):
    hook.write_bootstrap(_permission_entry("dict", True))
    hook.start()
    hook.write_bootstrap(_permission_entry("dict", False))
    hook.start()
    hook.logger.reset_mock()

    hook.write_bootstrap(_permission_entry("dict", "true"))
    hook.start()

    [message] = _ignored(hook)
    assert "ci does not hold this permission" in message


def test_the_warning_says_an_admin_is_still_an_admin(hook):
    hook.start()
    hook.logger.reset_mock()
    hook.write_bootstrap({"users": {"admin": {"admin": "false"}}})

    hook.start()

    [message] = _ignored(hook)
    assert "admin is currently an admin" in message
    assert "JSON true or false" in message


def test_the_warning_says_a_non_admin_is_not_an_admin(hook):
    hook.write_bootstrap({"users": {"ci": _user({}, admin=False)}})
    hook.start()
    hook.logger.reset_mock()
    hook.write_bootstrap({"users": {"ci": _user({}, admin="true")}})

    hook.start()

    [message] = _ignored(hook)
    assert "ci is not an admin" in message
    assert hook.db.get_api_user(username="ci", as_dict=True)["admin"] is False


# --------------------------------------------------------------------------- Biscuit keys


def test_keys_are_generated_once_and_reused_across_restarts(hook):
    hook.start()
    first = hook.keys()
    assert first[0] and first[1]
    assert stat.S_IMODE(hook.public.stat().st_mode) == 0o600
    assert stat.S_IMODE(hook.private.stat().st_mode) == 0o600

    hook.start()
    hook.start()

    assert hook.keys() == first, "no key supplied: the generated files keep being used (an upgrade keeps its tokens)"


def test_environment_keys_replace_existing_key_files(hook, monkeypatch):
    hook.start()
    old_public, old_private = hook.keys()
    new_public, new_private = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", new_public)
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", new_private)

    hook.start()

    assert hook.keys() == (new_public, new_private)
    assert (new_public, new_private) != (old_public, old_private)
    assert (hook.tmp_path / "public.hash").read_text() != "" and (hook.tmp_path / "private.hash").read_text() != ""
    assert stat.S_IMODE(hook.public.stat().st_mode) == 0o600
    assert stat.S_IMODE(hook.private.stat().st_mode) == 0o600
    assert not list(hook.tmp_path.glob(".*.tmp")) and not list(hook.tmp_path.glob("*.tmp")), "no temporary file is left behind"

    hook.start()
    assert hook.keys() == (new_public, new_private), "a second start with the same keys changes nothing"


def test_a_token_of_the_replaced_key_stops_verifying(hook, monkeypatch):
    hook.start()
    old_public, old_private = hook.keys()
    token = BiscuitBuilder('user("ci");').build(PrivateKey(old_private)).to_base64()
    Biscuit.from_base64(token, PublicKey(old_public))  # control: the old key verifies it

    new_public, new_private = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", new_public)
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", new_private)
    hook.start()

    with pytest.raises(Exception):
        Biscuit.from_base64(token, PublicKey(hook.public.read_text().strip()))


def test_environment_keys_on_a_fresh_volume_are_stored(hook, monkeypatch):
    public, private = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", public)
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", private)

    hook.start()

    assert hook.keys() == (public, private)


def test_environment_keys_win_over_files_edited_by_hand(hook, monkeypatch):
    public, private = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", public)
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", private)
    hook.start()
    stale_public, _ = _pair()
    hook.public.write_text(stale_public)  # the hash files still say "unchanged"

    hook.start()

    assert hook.keys() == (public, private)


def test_keys_from_docker_secrets_rotate_like_environment_keys(hook, monkeypatch):
    hook.start()
    public, private = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", "placeholder")  # so the update done by the hook is undone at teardown
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", "placeholder")
    monkeypatch.delenv("BISCUIT_PUBLIC_KEY")
    monkeypatch.delenv("BISCUIT_PRIVATE_KEY")
    hook.scope["handle_docker_secrets"] = lambda: {"BISCUIT_PUBLIC_KEY": public, "BISCUIT_PRIVATE_KEY": private}

    hook.start()

    assert hook.keys() == (public, private)


@pytest.mark.parametrize("which", ["BISCUIT_PUBLIC_KEY", "BISCUIT_PRIVATE_KEY"])
def test_half_a_pair_stops_the_start_and_leaves_the_files(hook, monkeypatch, which):
    hook.start()
    before = hook.keys()
    public, private = _pair()
    monkeypatch.setenv(which, public if which == "BISCUIT_PUBLIC_KEY" else private)

    with pytest.raises(SystemExit) as raised:
        hook.start()

    assert raised.value.code == 1
    assert "BISCUIT_PUBLIC_KEY" in hook.critical() and "BISCUIT_PRIVATE_KEY" in hook.critical()
    assert hook.keys() == before, "a failed rotation must not fall back to, or change, the old files"


def test_a_pair_whose_halves_do_not_match_stops_the_start(hook, monkeypatch):
    hook.start()
    before = hook.keys()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", _pair()[0])
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", _pair()[1])

    with pytest.raises(SystemExit) as raised:
        hook.start()

    assert raised.value.code == 1
    assert "match" in hook.critical()
    assert hook.keys() == before


@pytest.mark.parametrize("bad", ["not-hex", "zz" * 32, "ed25519/00"])
def test_a_malformed_key_stops_the_start(hook, monkeypatch, bad):
    hook.start()
    before = hook.keys()
    public, private = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", public)
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", bad)

    with pytest.raises(SystemExit) as raised:
        hook.start()

    assert raised.value.code == 1
    assert hook.critical()
    assert hook.keys() == before


def test_a_malformed_key_on_a_fresh_volume_stops_the_start_instead_of_generating(hook, monkeypatch):
    public, _ = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", public)
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", "not-hex")

    with pytest.raises(SystemExit):
        hook.start()

    assert not hook.public.exists() and not hook.private.exists(), "no silent fallback to generated keys"


def test_concurrent_writers_never_expose_a_partial_key_file(hook):
    write = hook.scope["_write_secret_file"]
    target = hook.tmp_path / "shared"
    values = ["a" * 4000, "b" * 4000]
    write(target, values[0])
    stop = threading.Event()
    seen = []

    def writer(value):
        while not stop.is_set():
            write(target, value)

    def reader():
        for _ in range(400):
            seen.append(target.read_text())

    writers = [threading.Thread(target=writer, args=(value,)) for value in values * 2]
    for thread in writers:
        thread.start()
    reader()
    stop.set()
    for thread in writers:
        thread.join()

    assert set(seen) <= set(values), "a reader saw an empty or half-written file"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert sorted(path.name for path in hook.tmp_path.iterdir() if path.name.startswith(".shared")) == []


def test_the_temporary_file_has_a_random_exclusive_name(hook, monkeypatch):
    created = []
    real_replace = hook.scope["replace"]
    monkeypatch.setitem(hook.scope, "replace", lambda src, dst: (created.append(Path(src).name), real_replace(src, dst)))
    write = hook.scope["_write_secret_file"]

    write(hook.tmp_path / "secret", "one")
    write(hook.tmp_path / "secret", "two")

    assert len(created) == 2 and created[0] != created[1], "the name must not be a function of the pid and thread id"


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_a_key_directory_that_is_not_writable_stops_the_start_and_leaves_the_files(hook, monkeypatch):
    keys_dir = hook.tmp_path / "keys"
    keys_dir.mkdir()
    for name, file_name in (
        ("BISCUIT_PUBLIC_KEY_FILE", "public"),
        ("BISCUIT_PRIVATE_KEY_FILE", "private"),
        ("BISCUIT_PUBLIC_KEY_HASH_FILE", "public.hash"),
        ("BISCUIT_PRIVATE_KEY_HASH_FILE", "private.hash"),
    ):
        hook.scope[name] = keys_dir / file_name
    hook.start()
    before = {path.name: path.read_text() for path in keys_dir.iterdir()}
    public, private = _pair()
    monkeypatch.setenv("BISCUIT_PUBLIC_KEY", public)
    monkeypatch.setenv("BISCUIT_PRIVATE_KEY", private)

    keys_dir.chmod(0o555)
    try:
        with pytest.raises(SystemExit) as raised:
            hook.start()
    finally:
        keys_dir.chmod(0o755)

    assert raised.value.code == 1
    assert "Permission denied" in hook.critical(), "the operator must read why the rotation did not happen"
    assert {path.name: path.read_text() for path in keys_dir.iterdir()} == before, "no file changed and no temporary file is left"


# --------------------------------------------------------------------------- admin value of a NEW user


def _demote_admin(hook):
    """The bootstrap file creates an admin only while none exists (one admin at most): demote the fixture's one first."""
    hook.start()  # generates the Biscuit keys, so that the start-up safety check passes
    hook.write_bootstrap({"users": {"admin": {"admin": False}}})
    hook.start()
    assert hook.db.get_api_user() is None
    hook.logger.reset_mock()


@pytest.mark.parametrize("value", ["false", "no", "true", "yes", 1, 0, "0", None, [], {}], ids=repr)
def test_a_non_boolean_admin_value_never_creates_an_admin(hook, value):
    _demote_admin(hook)
    hook.write_bootstrap({"users": {"ci": _user({}, admin=value)}})

    hook.start()

    assert hook.db.get_api_user(username="ci", as_dict=True)["admin"] is False
    assert hook.db.get_api_user() is None, "no admin was created"
    [message] = _ignored(hook)
    for part in ("ci", "admin", repr(value)):
        assert part in message


def test_a_json_true_still_creates_the_admin_and_false_a_plain_user(hook):
    _demote_admin(hook)
    hook.write_bootstrap({"users": {"boss": _user({}, admin=True), "ci": _user({}, admin=False)}})

    hook.start()

    assert hook.db.get_api_user(username="boss", as_dict=True)["admin"] is True
    assert hook.db.get_api_user(username="ci", as_dict=True)["admin"] is False
    assert _ignored(hook) == []


def test_a_new_user_without_the_key_is_not_an_admin_and_nothing_is_warned(hook):
    _demote_admin(hook)
    hook.write_bootstrap({"users": {"ci": _user({})}})

    hook.start()

    assert hook.db.get_api_user(username="ci", as_dict=True)["admin"] is False
    assert _ignored(hook) == []


def test_the_environment_credentials_still_create_the_admin(hook, monkeypatch):
    """`API_USERNAME` / `API_PASSWORD` take the other path (`admin=True` literal): the bootstrap file's reading is not involved."""
    hook.start()
    hook.write_bootstrap({"users": {"admin": {"admin": False}}})
    hook.start()
    assert hook.db.get_api_user() is None
    monkeypatch.setenv("API_USERNAME", "root")
    monkeypatch.setenv("API_PASSWORD", USER_PASSWORD)

    hook.start()

    assert hook.db.get_api_user(username="root", as_dict=True)["admin"] is True
