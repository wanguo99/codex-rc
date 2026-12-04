"""Account-scoped, explicitly saved prompt templates."""

from __future__ import annotations

import json
from sqlite3 import Connection

from pydantic import BaseModel, ConfigDict, Field, field_validator


from .domain import Conflict


class PromptRevisionConflict(Conflict):
    """A concurrent save changed the prompt library."""


class PromptLibraryView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    items: list[str] = Field(max_length=20)

    @field_validator("items")
    @classmethod
    def validate_items(cls, items: list[str]) -> list[str]:
        normalized = [text.strip() for text in items]
        if any(not text or len(text) > 2000 for text in normalized):
            raise ValueError("每条常用提示词须为 1–2000 字。")
        if len(set(normalized)) != len(normalized):
            raise ValueError("常用提示词不可重复。")
        return normalized


PROMPT_TABLE = """CREATE TABLE IF NOT EXISTS prompt_library (
    scope TEXT PRIMARY KEY, revision INTEGER NOT NULL, items TEXT NOT NULL
)"""


def read_prompts(conn: Connection, scope: str) -> PromptLibraryView:
    row = conn.execute("SELECT revision,items FROM prompt_library WHERE scope=?", (scope,)).fetchone()
    if row is None:
        return PromptLibraryView(revision=0, items=[])
    return PromptLibraryView(revision=row[0], items=json.loads(row[1]))


def write_prompts(conn: Connection, scope: str, value: PromptLibraryView) -> PromptLibraryView:
    """Caller holds the account database's write transaction."""
    current = read_prompts(conn, scope)
    if current.revision != value.revision:
        raise PromptRevisionConflict("常用提示词已在其他设备更新，请刷新后重新保存。")
    if current.items == value.items:
        return current
    saved = PromptLibraryView(revision=current.revision + 1, items=value.items)
    conn.execute(
        """INSERT INTO prompt_library(scope,revision,items) VALUES (?,?,?)
        ON CONFLICT(scope) DO UPDATE SET revision=excluded.revision,items=excluded.items""",
        (scope, saved.revision, json.dumps(saved.items, ensure_ascii=False)),
    )
    return saved
