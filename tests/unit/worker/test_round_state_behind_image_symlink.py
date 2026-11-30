"""The worker's job-driven cache round keeps and puts back its recovery state on the image layout (`/var/lib/bunkerweb` -> `/data/lib`).

See `tests/unit/push_configs/test_state_behind_image_symlink.py` for the layout and the defect. Here the state root the worker's round
(`worker/tasks.py`) reads and writes is the installed path behind the link, and the state it works from was made by the REAL capture write
of a full push, so a full push that cannot write its capture leaves these with nothing to promote or put back.
"""

import cache_restore
import pytest
from test_job_cache_recovery import REFUSED, Push
from test_job_reload_confirmation import Round
from test_state_serialization import SNAP, TASKS, _full_push


@pytest.fixture
def image(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    data_lib = base / "data" / "lib"
    data_lib.mkdir(parents=True)
    link = base / "var" / "lib" / "bunkerweb"
    link.parent.mkdir(parents=True)
    link.symlink_to(data_lib)
    installed = link / "accepted"
    monkeypatch.setattr(cache_restore, "STATE_ROOT", installed, raising=False)
    # raising=False: the constants are new, and the suite has to run (and fail on behaviour) against the code as found.
    resolved = cache_restore._resolved_below_parent(installed) if hasattr(cache_restore, "_resolved_below_parent") else installed
    monkeypatch.setattr(cache_restore, "RESOLVED_STATE_ROOT", resolved, raising=False)
    return installed


def _round(tmp_path, monkeypatch, image, instances, kind=Push):
    """A job round and a full push over the SAME state root behind the image link, with the state of each instance confirmed by that push."""
    job = kind(tmp_path, monkeypatch, instances)
    monkeypatch.setattr(TASKS, "STATE_ROOT", image)
    job.root = image
    push = _full_push(tmp_path, image)
    push._write_atomic = cache_restore.write_atomic
    fleet = SNAP.Fleet(push, [i["hostname"] for i in instances])
    for instance in instances:
        SNAP._push_and_confirm(push, tmp_path, fleet, [instance], "accepted")
    return job


def test_a_confirmed_round_promotes_its_cache_into_the_state_behind_the_link(tmp_path, monkeypatch, image):
    instance = SNAP._instance("bw-1")
    job = _round(tmp_path, monkeypatch, image, [instance])
    job.run()
    assert job.cache_of(instance) == {"job.txt": "new"}, "a later refused save would restore an older cache"
    assert job.leftovers() == [], "the round's capture is removed"


def test_a_refused_round_puts_the_accepted_cache_back_from_the_state_behind_the_link(tmp_path, monkeypatch, image):
    instance = SNAP._instance("bw-1")
    job = _round(tmp_path, monkeypatch, image, [instance], Round)
    job.responses["bw-1"] = REFUSED
    with pytest.raises(RuntimeError):
        job.run()
    assert job.disk["bw-1"] == {"cache.txt": "cache-accepted"}, "the cache of the last accepted state is what went back to the instance"
    assert job.cache_of(instance) == {"cache.txt": "cache-accepted"}, "and the state still holds it"
