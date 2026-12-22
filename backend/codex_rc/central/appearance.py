"""Account preferences independent of SSH targets and device layout."""

from hashlib import sha256
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, StrictBool, field_validator

from .schemas import StrictBody
from .update_state import read, write


class PersonalSettings(StrictBody):
    theme: Literal["system", "light", "dark"]
    chatWidth: int = Field(strict=True, ge=50, le=100)
    statusFields: list[Literal["model", "git", "context", "quota", "connection"]] = Field(max_length=5)
    renderAllMessages: StrictBool
    autoInteractionPopup: StrictBool
    terminalPasteEnter: StrictBool
    confirmSystemPaste: StrictBool
    notifications: list[Literal["approval", "question", "complete", "failure"]] = Field(
        default_factory=lambda: ["approval", "question", "complete", "failure"], max_length=4
    )

    @field_validator("statusFields")
    @classmethod
    def unique_fields(cls, fields):
        if len(set(fields)) != len(fields):
            raise ValueError("Duplicate status field")
        return fields


class AppearanceChange(StrictBody):
    revision: int = Field(strict=True, ge=0)
    settings: PersonalSettings


class AppearanceView(StrictBody):
    revision: int
    settings: PersonalSettings | None


def account_appearance(database: Path, identity, change: AppearanceChange | None = None):
    # Caller holds the repository write transaction across comparison and replacement.
    scope = "\0".join((database.name, identity.workspace_id, identity.user_id))
    name = "appearance-" + sha256(scope.encode()).hexdigest() + ".json"
    try:
        data = read(database.parent, name)
        if data and isinstance(data.get("settings"), dict) and "chatMargin" in data["settings"]:
            # A pixel margin has no unique percentage without the old viewport.
            data["settings"].pop("chatMargin")
            data["settings"].setdefault("chatWidth", 90)
        current = AppearanceChange.model_validate(data) if data else None
        revision = current.revision if current else 0
        if change is None:
            return AppearanceView(revision=revision, settings=current.settings if current else None)
        if change.revision != revision:
            raise HTTPException(409, "其他设备已修改设置，请重新打开设置。")
        saved = AppearanceView(revision=revision + 1, settings=change.settings)
        write(database.parent, name, saved.model_dump())
        return saved
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "个人设置暂时不可用。") from exc
