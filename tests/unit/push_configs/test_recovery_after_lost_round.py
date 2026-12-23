"""The extra full push the worker asks for after a failed round relies on this: a confirmed push writes a new record over one another run left pending."""

import test_snapshot_all_kinds as snapshot

import instance_state


def test_a_confirmed_full_push_makes_a_copy_left_pending_usable_again(tmp_path, monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    job = snapshot._load(tmp_path)
    row = snapshot._instance("bw-1")
    snapshot._state(job, row)
    instance_state.begin_publication(job.CONFIRMED_SET_PATH, row, instance_state.Owner())  # a round that never confirmed
    assert job._confirmed_set(row) is None
    assert instance_state.pending_hosts(job.CONFIRMED_SET_PATH, [row]) == ["bw-1"]

    job._PUBLICATION_OWNER = instance_state.Owner()
    job._begin_publications([row])
    snapshot._live(job, "candidate")
    capture = job._new_capture()
    fleet = snapshot.Fleet(job, ["bw-1"])
    assert job._push_captured(fleet._caller([row]), [row], snapshot._rendered(tmp_path, "candidate"), capture)
    assert job._remember_confirmed_set(capture, [row]) == []

    assert job._confirmed_set(row) is not None
    assert instance_state.pending_hosts(job.CONFIRMED_SET_PATH, [row]) == []
