"""Account preferences independent of SSH targets and device layout."""

import json
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field, StrictBool, field_validator

from .schemas import StrictBody
from .personal import personal_db
from .update_state import read


class PopupException(StrictBody):
    target: Annotated[str, Field(min_length=1, max_length=512)]
    threadId: Annotated[str, Field(min_length=1, max_length=512)]


class PersonalSettings(StrictBody):
    theme: Literal["system", "light", "dark"]
    chatWidth: int = Field(strict=True, ge=50, le=100)
    statusFields: list[
        Literal[
            "model",
            "effort",
            "permission",
            "resetTime",
            "resetCountdown",
            "git",
            "context",
            "quota",
            "connection",
        ]
    ] = Field(max_length=9)
    renderAllMessages: StrictBool
    autoInteractionPopup: StrictBool
    popupExceptions: list[PopupException] = Field(default_factory=list)
    mutedSessions: list[PopupException] = Field(default_factory=list)
    pushFollowsPopup: StrictBool = False
    terminalPasteEnter: StrictBool
    syncReading: StrictBool = True
    confirmSystemPaste: StrictBool
    notifications: list[Literal["approval", "question", "complete", "failure"]] = Field(
        default_factory=lambda: ["approval", "question", "complete", "failure"], max_length=4
    )

    def is_muted(self, target: str, thread: str) -> bool:
        return any(item.target == target and item.threadId == thread for item in self.mutedSessions)

    def allows_notification(self, target: str, thread: str, kind: str) -> bool:
        if kind not in self.notifications or self.is_muted(target, thread):
            return False
        if not self.pushFollowsPopup:
            return True
        exception = any(item.target == target and item.threadId == thread for item in self.popupExceptions)
        return self.autoInteractionPopup != exception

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
    view, _ = appearance_with_mute_changes(database, identity, change)
    return view


def appearance_with_mute_changes(database: Path, identity, change: AppearanceChange | None):
    """Read the old and new mute scopes within the same settings transaction."""
    with personal_db(database) as db:
        db.execute("BEGIN IMMEDIATE")
        return _appearance(db, database, identity, change)


def _appearance(db, database, identity, change):
    key = (identity.workspace_id, identity.user_id)
    row = db.execute("SELECT data FROM appearance WHERE workspace=? AND user=?", key).fetchone()

    def save(view):
        db.execute(
            "INSERT OR REPLACE INTO appearance VALUES(?,?,?)",
            (*key, json.dumps({**view.model_dump(), "statusFieldsVersion": 2})),
        )

    scope = "\0".join((database.name, identity.workspace_id, identity.user_id))
    name = "appearance-" + sha256(scope.encode()).hexdigest() + ".json"
    try:
        data = json.loads(row[0]) if row else read(database.parent, name)
        if data and isinstance(data.get("settings"), dict) and "chatMargin" in data["settings"]:
            # A pixel margin has no unique percentage without the old viewport.
            data["settings"].pop("chatMargin")
            data["settings"].setdefault("chatWidth", 90)
        if data is not None and not isinstance(data, dict):
            raise ValueError("Invalid appearance")
        version = data.pop("statusFieldsVersion", 1) if data else 1
        current = AppearanceChange.model_validate(data) if data else None
        if current and "mutedSessions" not in current.settings.model_fields_set:
            # The old mute shortcut recorded an exception to the global popup
            # default. With inline as the default, exceptions explicitly allow popups.
            if current.settings.autoInteractionPopup:
                current.settings.mutedSessions = current.settings.popupExceptions
                current.settings.popupExceptions = []
        if current and version == 1:
            # Previously permission was unconditional and two controls were grouped.
            fields = current.settings.statusFields
            if "model" in fields:
                fields.insert(fields.index("model") + 1, "effort")
            fields.append("permission")
            if "quota" in fields:
                fields.extend(["resetTime", "resetCountdown"])
        if current and not row:
            save(current)
        revision = current.revision if current else 0
        if change is None:
            return AppearanceView(revision=revision, settings=current.settings if current else None), set()
        if change.revision != revision:
            raise HTTPException(409, "其他设备已修改设置，请重新打开设置。")
        if current and "mutedSessions" not in change.settings.model_fields_set:
            # A previous client saving unrelated preferences cannot clear mutes.
            change.settings.mutedSessions = current.settings.mutedSessions
        saved = AppearanceView(revision=revision + 1, settings=change.settings)
        save(saved)
        before = {(s.target, s.threadId) for s in current.settings.mutedSessions} if current else set()
        after = {(s.target, s.threadId) for s in change.settings.mutedSessions}
        return saved, before ^ after
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "个人设置暂时不可用。") from exc
