"""A view marks itself a read-only POST with `bw_read_only_post = True` (dev 4e224d760).

Datatable and query endpoints use POST for their payload but never store anything, so a reader must
reach them. The allowlist in `app/models/biscuit.py` names core endpoints; a plugin cannot add to it,
so a PRO or external plugin's `/<id>/fetch` resolved as `write` and showed a reader an empty table.
The marker is an attribute on the view function, which a plugin controls and the core list does not.

Both the pure resolver and the shipped middleware run, with a real reader token.
"""

import pytest
from flask import Flask

from test_mfa_pending_access import _as, biscuit_module, keypair  # noqa: F401 (fixtures)


@pytest.fixture
def app(biscuit_module, keypair, tmp_path):  # noqa: F811
    public_key = tmp_path / "biscuit.pub"
    public_key.write_text(str(keypair.public_key))

    application = Flask("bw_ui_reader_marker_test")
    application.secret_key = "test"
    application.config.update(BISCUIT_PUBLIC_KEY_PATH=str(public_key), CHECK_PRIVATE_IP=False)
    biscuit_module.BiscuitMiddleware(application)

    def read_probe():
        return "read probe"

    read_probe.bw_read_only_post = True
    application.add_url_rule("/probe/read", "probe_read", read_probe, methods=["POST"])
    application.add_url_rule("/probe/write", "probe_write", lambda: "write probe", methods=["POST"])
    # One URL, two views: the marker sits on the GET view only, so the POST must stay a write.
    application.add_url_rule("/probe/page", "probe_page", read_probe, methods=["GET"])
    application.add_url_rule("/probe/page", "probe_page_write", lambda: "page write", methods=["POST"])
    return application


def _view(marker):
    def view():
        pass

    view.bw_read_only_post = marker
    return view


def test_a_marked_post_view_resolves_as_read(biscuit_module):  # noqa: F811
    assert biscuit_module.resolve_operation("POST", "/x", "bp.x", "/x", view=_view(True)) == "read"


@pytest.mark.parametrize("marker", ["yes", 1, None, False])
def test_the_marker_must_be_the_literal_true(biscuit_module, marker):  # noqa: F811
    assert biscuit_module.resolve_operation("POST", "/x", "bp.x", "/x", view=_view(marker)) == "write"


def test_an_unmarked_post_view_is_a_write(biscuit_module):  # noqa: F811
    assert biscuit_module.resolve_operation("POST", "/x", "bp.x", "/x", view=lambda: None) == "write"
    assert biscuit_module.resolve_operation("POST", "/x", "bp.x", "/x") == "write"


def test_the_marker_only_covers_post(biscuit_module, monkeypatch):  # noqa: F811
    monkeypatch.setitem(biscuit_module.OPERATIONS, "PUT", "write")
    assert biscuit_module.resolve_operation("PUT", "/x", "bp.x", "/x", view=_view(True)) == "write"


def test_a_reader_post_to_a_marked_view_reaches_it(app, biscuit_module, keypair):  # noqa: F811
    response = _as(app, biscuit_module, keypair, "reader").post("/probe/read")

    assert (response.status_code, response.data) == (200, b"read probe")


def test_a_reader_post_to_an_unmarked_view_is_refused(app, biscuit_module, keypair):  # noqa: F811
    assert _as(app, biscuit_module, keypair, "reader").post("/probe/write").status_code == 403


def test_a_marker_on_the_get_view_does_not_open_the_post_view(app, biscuit_module, keypair):  # noqa: F811
    client = _as(app, biscuit_module, keypair, "reader")

    assert client.get("/probe/page").data == b"read probe"
    assert client.post("/probe/page").status_code == 403
