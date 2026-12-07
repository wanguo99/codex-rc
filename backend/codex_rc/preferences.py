"""Account-scoped, revisioned UI preferences. Never stores messages or drafts."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field
from .session_tags import TagData


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=32)


class PreferenceData(TagData):
    model_config = ConfigDict(extra="forbid")
    pins: list[str] = Field(default_factory=list, max_length=100)
    manualOrder: list[str] = Field(default_factory=list, max_length=2000)
    hidden: list[str] = Field(default_factory=list, max_length=1000)
    groups: list[Group] = Field(default_factory=list, max_length=50)
    assignments: dict[str, str] = Field(default_factory=dict, max_length=2000)
    seen: dict[str, str | None] = Field(default_factory=dict, max_length=2000)
