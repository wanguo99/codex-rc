"""Account preferences independent of SSH targets and device layout."""

import json
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field, StrictBool, field_validator

from .schemas import StrictBody
from .personal import personal_db, thread_deleted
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
        return not self.pushFollowsPopup or self.autoInteractionPopup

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


def account_appearance(database: Path, identity, change: AppearanceChange | None = None, *, registry=None):
    view, _ = appearance_with_mute_changes(database, identity, change, registry=registry)
    return view


def appearance_with_mute_changes(
    database: Path, identity, change: AppearanceChange | None, *, registry=None, mute_owners=None
):
    """Compute affected sessions inside the same transaction as the settings write."""
    with personal_db(database, timeout=1 if change is not None else 0) as db:
        if change is not None:
            db.execute("BEGIN IMMEDIATE")
        # Never hold the shared repository lock while waiting for a personal writer.
        # A separate read transaction keeps authorization valid through commit.
        with registry.repo.inspect(database) if registry else nullcontext() as auth:
            if registry:
                registry.require_active(auth, identity)
            view = read_appearance(db, database, identity, import_legacy=change is None)
            changed = set()
            if change is not None:
                if change.revision != view.revision:
                    raise HTTPException(409, "其他设备已修改设置，请重新打开设置。")
                if view.settings and "mutedSessions" not in change.settings.model_fields_set:
                    # Older clients can still update unrelated preferences without clearing mutes.
                    change.settings.mutedSessions = view.settings.mutedSessions
                change.settings.popupExceptions = []  # Accept legacy clients without retaining overrides.
                before = (
                    {(s.target, s.threadId) for s in view.settings.mutedSessions} if view.settings else set()
                )
                after = {(s.target, s.threadId) for s in change.settings.mutedSessions}
                changed = before ^ after
                for target, thread in changed:
                    key = (identity.workspace_id, identity.user_id, target, thread)
                    db.execute(
                        "DELETE FROM thread_mute_owners WHERE workspace=? AND user=? AND target=? AND thread=?",
                        key,
                    )
                    # A legacy/offline mute has no verified native-account
                    # provenance. Never guess its owner during deferred cleanup.
                    scope = (mute_owners or {}).get((target, thread))
                    if scope and (target, thread) in after:
                        if thread_deleted(db, target, scope, thread):
                            raise HTTPException(409, "该会话已删除，请刷新。")
                        db.execute("INSERT INTO thread_mute_owners VALUES(?,?,?,?,?)", (*key, scope))
                view = AppearanceView(revision=view.revision + 1, settings=change.settings)
                _store(db, identity, view)
            db.commit()
            return view, changed


def remove_deleted_mutes(db, path, owner, target, scope, threads):
    """Drop only associations confirmed at the moment a mute was added."""
    prefix = (owner.workspace_id, owner.user_id, target, scope)
    ids = threads.intersection(
        row[0]
        for row in db.execute(
            "SELECT thread FROM thread_mute_owners WHERE workspace=? AND user=? AND target=? AND scope=?",
            prefix,
        )
    )
    if not ids:
        return None
    view = read_appearance(db, path, owner)
    db.executemany(
        "DELETE FROM thread_mute_owners WHERE workspace=? AND user=? AND target=? AND scope=? AND thread=?",
        ((*prefix, ident) for ident in ids),
    )
    if not view.settings:
        return None
    changed = {
        (item.target, item.threadId)
        for item in view.settings.mutedSessions
        if item.target == target and item.threadId in ids
    }
    if not changed:
        return None
    view.settings.mutedSessions = [
        item for item in view.settings.mutedSessions if (item.target, item.threadId) not in changed
    ]
    view.revision += 1
    _store(db, owner, view)
    return changed, view.revision


def _store(db, identity, view, *, importing=False):
    sql = "INSERT OR IGNORE" if importing else "INSERT OR REPLACE"
    return db.execute(
        sql + " INTO appearance VALUES(?,?,?)",
        (
            identity.workspace_id,
            identity.user_id,
            json.dumps({**view.model_dump(), "statusFieldsVersion": 2}),
        ),
    ).rowcount


def read_appearance(db, database, identity, *, import_legacy=False):
    """Read inside the caller's transaction, including when checking a reading-position write."""
    key = (identity.workspace_id, identity.user_id)
    row = db.execute("SELECT data FROM appearance WHERE workspace=? AND user=?", key).fetchone()
    try:
        if row:
            data = json.loads(row[0])
        else:
            scope = "\0".join((database.name, *key))
            name = "appearance-" + sha256(scope.encode()).hexdigest() + ".json"
            data = read(database.parent, name)
        if not isinstance(data, dict) or (row and not data):
            raise ValueError("Invalid appearance")
        if data and isinstance(data.get("settings"), dict) and "chatMargin" in data["settings"]:
            # A pixel margin has no unique percentage without the old viewport.
            data["settings"].pop("chatMargin")
            data["settings"].setdefault("chatWidth", 90)
        version = data.pop("statusFieldsVersion", 1) if data else 1
        current = AppearanceChange.model_validate(data) if data else None
        if current:
            # Only pre-mute clients used the global popup exception as their mute list.
            if (
                "mutedSessions" not in current.settings.model_fields_set
                and current.settings.autoInteractionPopup
            ):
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
        if current and not row and import_legacy and not _store(db, identity, current, importing=True):
            # Another device populated this account after our first read.
            return read_appearance(db, database, identity)
        return AppearanceView(
            revision=current.revision if current else 0, settings=current.settings if current else None
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "个人设置暂时不可用。") from exc
