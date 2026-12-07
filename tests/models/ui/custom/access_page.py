from typing import Any, List, Literal, Optional

from pydantic import field_validator

from models.ui.custom import CustomBase
from models.ui.step_base import parse_expect_rows


class Access_Page(CustomBase):
    type: Literal["access_page"] = "access_page"
    by: Literal["xpath"] = "xpath"
    page: str
    # Table id(s) that must hold at least one row once the page has loaded
    expect_rows: Optional[List[str]] = None

    @field_validator("expect_rows", mode="before")
    @classmethod
    def check_expect_rows(cls, value: Any):
        return parse_expect_rows(value)


__all__ = ("Access_Page",)
