"""``_moved_port_groups`` reads the fleet's port lists once per pass; its answer must not change.

The helper used to rebuild the fleet's list for every group of every service by walking the whole config (``db_config`` and
the incoming ``config`` carry every service's keys), so a save was quadratic in the number of services and the dry run of
``save_config`` (which runs the per-service pass a second time) paid for it twice. The walk now happens once, in
``_sc_collect_multisite_data``. These cases compare the new answer with the old expression on shapes that matter: a
list that moved, an unchanged one, a repetition only the fleet has, the incoming config overriding the stored one, and
keys that merely look like port list members.
"""

import itertools

import pytest
from db_methods.config_save import _fleet_port_lists, _moved_port_groups, _SaveConfigContext  # type: ignore
from ports import list_moved, port_list_setting  # type: ignore

SETTINGS = {"HTTP_PORT": {"default": "8080"}, "HTTPS_PORT": {"default": "8443"}}


def _reference(ctx: _SaveConfigContext, service_config: dict) -> set:
    """The expression this helper used before: the fleet rebuilt from both dicts for each group."""
    moved = set()
    for group in {port_list_setting(key) for key in service_config} - {None}:
        setting = ctx.settings_dict.get(group)
        if setting is None:
            continue
        fleet = {key: value for source in (ctx.db_config, ctx.config) for key, value in source.items() if port_list_setting(key) == group}
        fleet.setdefault(group, setting["default"])
        if list_moved(service_config, fleet, group):
            moved.add(group)
    return moved


def _ctx(db_config: dict, config: dict) -> _SaveConfigContext:
    return _SaveConfigContext(config=config, db_config=db_config, method="ui", normalized_file_names={}, settings_dict=SETTINGS)


DB = [
    {},
    {"HTTP_PORT": "9000"},
    {"HTTP_PORT": "8080", "HTTP_PORT_1": "8081"},
    {"HTTPS_PORT": "9443", "HTTPS_PORT_2": "9444", "LISTEN_STREAM_PORT_SSL": "1"},
]
INCOMING = [
    {},
    {"HTTP_PORT": "9000", "HTTP_PORT_1": "9001"},
    {"HTTP_PORT_1": ""},
    {"HTTPS_PORT": "8443", "HTTPS_PORT_1": "8444", "HTTP_PORT_X": "1", "app.example.com_HTTP_PORT": "1"},
]
SERVICES = [
    {},
    {"HTTP_PORT": "8080"},
    {"HTTP_PORT": "9000"},
    {"HTTP_PORT": "8080", "HTTP_PORT_1": "8081"},
    {"HTTP_PORT_1": "8081"},
    {"HTTPS_PORT": "8443", "HTTPS_PORT_1": "8444"},
    {"HTTP_PORT": "8080", "HTTPS_PORT": "9443", "HTTPS_PORT_2": "9444"},
    {"UNKNOWN_PORT": "1", "HTTP_PORT_SSL": "2"},
]


@pytest.mark.parametrize(("db_config", "config", "service"), list(itertools.product(DB, INCOMING, SERVICES)))
def test_the_fleet_read_once_gives_the_answer_of_the_per_group_walk(db_config, config, service):
    ctx = _ctx(db_config, config)
    expected = _reference(ctx, service)

    assert _moved_port_groups(ctx, service) == expected  # no precomputed fleet: the fallback walks once itself
    ctx.fleet_port_lists = _fleet_port_lists(ctx)
    assert _moved_port_groups(ctx, service) == expected


def test_the_precomputed_fleet_is_not_modified_by_the_default_of_a_base_member():
    ctx = _ctx({}, {})
    ctx.fleet_port_lists = _fleet_port_lists(ctx)

    assert _moved_port_groups(ctx, {"HTTP_PORT": "9000"}) == {"HTTP_PORT"}
    assert ctx.fleet_port_lists == {}, "the declared default was written into the shared fleet map"
    assert _moved_port_groups(ctx, {"HTTP_PORT": "8080"}) == set()


def test_the_incoming_config_wins_per_key_and_keeps_the_stored_order():
    ctx = _ctx({"HTTP_PORT": "1", "HTTP_PORT_1": "2"}, {"HTTP_PORT": "3", "OTHER": "x"})

    assert _fleet_port_lists(ctx) == {"HTTP_PORT": {"HTTP_PORT": "3", "HTTP_PORT_1": "2"}}
    assert list(_fleet_port_lists(ctx)["HTTP_PORT"]) == ["HTTP_PORT", "HTTP_PORT_1"]
