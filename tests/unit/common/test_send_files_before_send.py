"""`ApiCaller.send_files(before_send=...)`: a caller's last check runs after the archive is built and before the first request.

The worker verifies its reload lease there. Verifying before the call left the compression (and whatever the caller did to size the
push) between the check and the bytes leaving; a lease that changed hands in that gap did not stop the send.
"""

import pytest

from ApiCaller import ApiCaller


class _Sequence(ApiCaller):
    """Records the order of what happens; the wire is `send_to_apis`."""

    def __init__(self, events):
        super().__init__()
        self.events = events

    def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
        self.events.append(("request", files["archive.tar.gz"].read() != b""))
        return True, {}


@pytest.fixture()
def payload(tmp_path):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "job.list").write_text("1.2.3.4\n", encoding="utf-8")
    return (tmp_path / "cache").as_posix()


def test_the_check_runs_once_after_the_archive_and_before_the_first_request(payload):
    events = []
    caller = _Sequence(events)
    assert caller.send_files(payload, "/cache", before_send=lambda: events.append(("check", None))) is True
    assert events == [("check", None), ("request", True)], "the archive is already built when the check runs, and the body is intact after it"


def test_a_check_that_raises_sends_nothing_and_the_error_propagates(payload):
    events = []

    def refuse():
        raise RuntimeError("not yours any more")

    with pytest.raises(RuntimeError, match="not yours any more"):
        _Sequence(events).send_files(payload, "/cache", before_send=refuse)
    assert events == [], "no request left"


def test_without_the_check_nothing_changes(payload):
    events = []
    assert _Sequence(events).send_files(payload, "/cache") is True
    assert events == [("request", True)]


def test_the_check_comes_after_the_tar_is_built(payload, monkeypatch):
    import ApiCaller as module

    events = []
    real = module.tar_open

    def tar(*args, **kwargs):
        events.append("tar")
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "tar_open", tar)
    _Sequence(events).send_files(payload, "/cache", before_send=lambda: events.append("check"))
    assert events[:2] == ["tar", "check"]
