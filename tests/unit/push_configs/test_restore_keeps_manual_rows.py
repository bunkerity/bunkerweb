"""A put-back is no deletion by the operator.

On Linux and in the all-in-one image the instance's custom configs folder is the scheduler's source folder. Putting the
last accepted files back after a refused reload removes what was added since, while the manifest still says the folder
held it: the next scan then withdrew those rows.
"""

from unittest.mock import Mock

from test_push_configs_manual_files import _config, _put, push_configs  # noqa: F401


def test_a_put_back_is_not_evidence_that_the_operator_deleted_a_file(push_configs, monkeypatch):  # noqa: F811
    import custom_configs_drift  # type: ignore
    import instance_state  # type: ignore

    root = push_configs.CUSTOM_CONFIGS_PATH
    old = _put(root, "modsec/old.conf", b"# accepted")
    ui = _put(root, "modsec/ui.conf", b"# as pushed")
    new = _put(root, "modsec/new.conf", b"# added since")
    root.joinpath(".bw-managed").touch()
    custom_configs_drift.write_projection(root, configs=[_config("ui", b"# as pushed", method="ui", _type="modsec")])

    manifest = Mock(tree=Mock(refused=[]))
    manifest.get.return_value = None
    monkeypatch.setattr(instance_state, "open_state", lambda *a, **k: manifest)
    monkeypatch.setattr(instance_state, "has_configuration", lambda *a: True)
    monkeypatch.setattr(instance_state, "kind_directory", lambda _s, _m, kind: kind)
    monkeypatch.setattr(instance_state, "unlisted_entries", lambda *a: [])

    def swap(_caller, _source, endpoint, **_kwargs):
        if endpoint == "/custom_configs":
            new.unlink()  # what the instance's swap does to a file the accepted folder does not hold
            ui.write_bytes(b"# accepted before")  # an older content of a web UI config
            _put(root, "modsec/deleted.conf", b"# deleted since")  # a config the accepted folder still holds
        return True

    push_configs._push_one_kind = swap
    push_configs._push_configs = lambda *a: True
    push_configs._build_api_caller = lambda *a, **k: Mock()

    assert push_configs._restore_accepted_files("state", {"hostname": "bw"}) is True

    written = custom_configs_drift.read_projection()
    assert "modsec/new.conf" not in written, "its absence would withdraw the row"
    assert custom_configs_drift.is_as_written(root, ui, written), "read as a hand edit, it would replace the web UI row"
    assert custom_configs_drift.read_database_files() == {"modsec/ui.conf", "modsec/deleted.conf"}, "a deleted config would be imported again"
    assert old.relative_to(root).as_posix() in written
