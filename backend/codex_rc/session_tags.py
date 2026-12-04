"""Bounded, account-scoped session labels; never contain transcript content."""

from __future__ import annotations

import unicodedata
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from .domain import Conflict

TagId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
TagThreadId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
TagColor = Literal["gray", "red", "orange", "yellow", "green", "blue", "purple", "pink"]
TagIds = Annotated[list[TagId], Field(max_length=16)]


class SessionTag(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: TagId
    label: str = Field(min_length=1, max_length=32)
    color: TagColor = "gray"
    symbol: str = Field(default="", max_length=8)

    @field_validator("label", "symbol")
    @classmethod
    def safe_text(cls, value: str) -> str:
        value = value.strip()
        if any(unicodedata.category(char) == "Cc" for char in value):
            raise ValueError("标签不能包含控制字符")
        return value

    @field_validator("label")
    @classmethod
    def nonempty_label(cls, value: str) -> str:
        if not value:
            raise ValueError("标签名称不能为空")
        return value


class TagData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tags: list[SessionTag] = Field(default_factory=list, max_length=64)
    tagAssignments: dict[TagThreadId, TagIds] = Field(default_factory=dict, max_length=2000)

    def validate_tags(self, old: TagData) -> None:
        # Older clients do not send the additive fields; preserve both atomically.
        present = {"tags", "tagAssignments"} & self.model_fields_set
        if not present:
            self.tags = old.tags
            self.tagAssignments = old.tagAssignments
        elif len(present) != 2:
            raise Conflict("请同时提供标签定义及会话标签。")
        ids = {tag.id for tag in self.tags}
        if len(ids) != len(self.tags):
            raise Conflict("标签标识重复。")
        if any(
            len(values) != len(set(values)) or not set(values) <= ids
            for values in self.tagAssignments.values()
        ):
            raise Conflict("会话标签不存在或重复。")
        self.tagAssignments = {ident: values for ident, values in self.tagAssignments.items() if values}
