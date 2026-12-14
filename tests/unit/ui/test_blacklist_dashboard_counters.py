"""The blacklist page must survive a counter it has no card for (dev d82ad0ec1).

The Lua side counts every denial as ``counter_failed_<id>``: header-rule hits (``header``) and composite-rule hits (``rule``) have
no card, so ``ret[key]["value"] = ...`` raised ``KeyError`` and the whole dashboard answered an error. A header card exists now; a
counter with no card at all (``rule``, anything added later) is skipped.
"""

import importlib.util
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[3]


def _pre_render(metrics):
    path = ROOT / "src" / "common" / "core" / "blacklist" / "ui" / "actions.py"
    spec = importlib.util.spec_from_file_location("test_blacklist_actions", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    instances = Mock()
    instances.get_metrics.return_value = metrics
    return module.pre_render(bw_instances_utils=instances)


def test_header_and_unknown_counters_do_not_raise():
    result = _pre_render({"counter_failed_header": 4, "counter_failed_uri": 2, "counter_failed_rule": 3, "counter_failed_future": 9})

    assert "error" not in result
    assert result["counter_failed_header"]["value"] == 4
    assert result["counter_failed_uri"]["value"] == 2
    assert "counter_failed_rule" not in result
    assert "counter_failed_future" not in result


def test_the_known_counters_still_fill_their_cards():
    result = _pre_render({"counter_failed_ip": 7, "counter_failed_ua": 1})

    assert result["counter_failed_ip"]["value"] == 7
    assert result["counter_failed_ua"]["value"] == 1
    assert result["counter_failed_header"]["value"] == 0
