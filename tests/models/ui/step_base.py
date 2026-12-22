from re import compile as re_compile
from typing import Any, List, Optional

from pydantic import BaseModel, field_validator

# A table id goes into a DOM lookup: keep to what an HTML id realistically is
TABLE_ID = re_compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


def parse_expect_rows(value: Any) -> Optional[List[str]]:
    """`expect_rows` takes one table id or a list of them; None when there is nothing to check."""
    if value in (None, "", []):
        return None
    ids = [value] if isinstance(value, str) else value
    if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) and TABLE_ID.match(i) for i in ids):
        raise ValueError(f"expect_rows must be a table id or a list of table ids, got {value!r}")
    return list(ids)


class StepBase(BaseModel):
    type: str
    sleep: float = 0.3


class PageStepBase(StepBase):
    # Table id(s) that must hold at least one row once the page has loaded
    expect_rows: Optional[List[str]] = None

    @field_validator("expect_rows", mode="before")
    @classmethod
    def check_expect_rows(cls, value: Any):
        return parse_expect_rows(value)
