"""The request models and the update route refuse an instance name, server name or HTTPS port the database could not hold."""

import pytest
import schemas
from pydantic import ValidationError

from test_instance_tls_routes import _load_update_instance
from unittest.mock import Mock


@pytest.mark.parametrize("model", [schemas.InstanceCreateRequest, schemas.InstanceUpdateRequest])
@pytest.mark.parametrize("field", ["name", "server_name"])
class TestTextLength:
    def _build(self, model, **kwargs):
        return model(**({"hostname": "bw-1"} if model is schemas.InstanceCreateRequest else {}), **kwargs)

    def test_256_characters_are_accepted(self, model, field):
        assert getattr(self._build(model, **{field: "x" * 256}), field) == "x" * 256

    def test_257_characters_are_refused(self, model, field):
        with pytest.raises(ValidationError):
            self._build(model, **{field: "x" * 257})


@pytest.mark.parametrize("value", [0, 65536, 70000, -5])
def test_the_update_route_refuses_an_https_port_out_of_range(value):
    db = Mock()
    route = _load_update_instance(db)
    module_globals = route.__globals__
    module_globals["_validate_port"] = _real_validate_port()

    response = route("bw-1", schemas.InstanceUpdateRequest(https_port=value))

    assert response.status_code == 422
    assert "https_port" in response.content["message"]
    db.update_instance_fields.assert_not_called()


def _real_validate_port():
    from pathlib import Path
    from typing import Optional
    import ast

    path = Path(__file__).resolve().parents[3] / "src" / "api" / "app" / "routers" / "instances.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_validate_port")
    scope: dict = {"Optional": Optional}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), scope)  # noqa: S102
    return scope["_validate_port"]


@pytest.mark.parametrize("model", [schemas.InstanceCreateRequest, schemas.InstanceUpdateRequest])
def test_an_empty_method_is_refused_and_none_means_not_supplied(model):
    row = {"hostname": "bw-1"} if model is schemas.InstanceCreateRequest else {}
    assert model(**row, method=None).method is None

    with pytest.raises(ValidationError):
        model(**row, method="")


@pytest.mark.parametrize("column", ["type", "status", "method", "tls_mode"])
def test_the_bulk_update_refuses_an_empty_enum_value(column):
    def build(**row):
        return schemas.BulkUpdateInstancesRequest(instances=[{"hostname": "bw-1", "env": {}, **row}], method="autoconf")

    build()
    build(**{column: None})

    with pytest.raises(ValidationError):
        build(**{column: ""})
