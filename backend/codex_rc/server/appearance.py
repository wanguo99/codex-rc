"""Account preferences independent of SSH targets and device layout."""

import json
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal, get_args

from fastapi import HTTPException
from pydantic import Field, StrictBool, field_validator

from .schemas import StrictBody
from .personal import personal_db, thread_deleted
from .update_state import read


SessionMenuAction = Literal[
    "pin",
    "rename",
    "mute",
    "copyId",
    "search",
    "details",
    "plan",
    "goal",
    "children",
    "copyResume",
    "unarchive",
    "delete",
]
DEFAULT_MENU_ORDER = get_args(SessionMenuAction)
ChatButton = Literal["plan", "terminal", "planMode"]
DEFAULT_CHAT_BUTTONS = get_args(ChatButton)
LAYOUT_FIELDS = {"sessionMenuActions", "sessionMenuOrder", "planStageOrder", "chatSwipeLeft", "chatButtons"}


def default_session_menu_actions() -> list[SessionMenuAction]:
    return ["plan", "goal", "children", "copyResume"]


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
    sessionMenuActions: list[SessionMenuAction] = Field(
        default_factory=default_session_menu_actions,
        max_length=len(DEFAULT_MENU_ORDER),
        json_schema_extra={"uniqueItems": True},
        description=(
            "Ordered session shortcuts. An empty list hides all shortcuts. Omit to keep the saved order. "
            "Defaults to plan, goal, children, copyResume."
        ),
    )
    sessionMenuOrder: list[SessionMenuAction] = Field(
        default_factory=lambda: list(DEFAULT_MENU_ORDER),
        min_length=len(DEFAULT_MENU_ORDER),
        max_length=len(DEFAULT_MENU_ORDER),
        json_schema_extra={"uniqueItems": True},
        description=(
            "All session actions, each exactly once. Defaults to the listed enum order. "
            "Omit to keep the saved order. Independent of sessionMenuActions."
        ),
    )
    planStageOrder: Literal["reverse", "forward", "unfinished"] = Field(
        default="reverse", description="Work plan stage display order. Omit to keep the saved order."
    )
    chatSwipeLeft: Literal["plan", "menu"] = Field(
        default="plan", description="Mobile chat left-swipe destination. Omit to keep the saved choice."
    )
    chatButtons: list[ChatButton] = Field(
        default_factory=lambda: list(DEFAULT_CHAT_BUTTONS),
        max_length=len(DEFAULT_CHAT_BUTTONS),
        json_schema_extra={"uniqueItems": True},
        description=(
            "Visible chat controls. Defaults to all three. An empty list hides them all. "
            "Omit to keep the saved selection. Does not change permissions or the active mode."
        ),
    )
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

    @field_validator("statusFields", "sessionMenuActions", "sessionMenuOrder", "chatButtons")
    @classmethod
    def unique_fields(cls, fields):
        if len(set(fields)) != len(fields):
            raise ValueError("Duplicate preference item")
        return fields


class AppearanceChange(StrictBody):
    revision: int = Field(strict=True, ge=0)
    settings: PersonalSettings


class AppearanceView(StrictBody):
    revision: int
    settings: PersonalSettings | None


def account_appearance(database: Path, identity, change: AppearanceChange | None = None, *, registry=None):
    view, _, _ = appearance_with_changes(database, identity, change, registry=registry)
    return view


def appearance_with_changes(
    database: Path, identity, change: AppearanceChange | None, *, registry=None, mute_owners=None
):
    """Compare mute membership and shared display preferences in the settings transaction."""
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
            layout_changed = False
            if change is not None:
                if change.revision != view.revision:
                    raise HTTPException(409, "其他设备已修改设置，请重新打开设置。")
                # Older clients omit fields they do not know. An explicitly
                # empty shortcut list is a real edit, not an omitted value.
                if view.settings:
                    for name in (*LAYOUT_FIELDS, "mutedSessions"):
                        if name not in change.settings.model_fields_set:
                            setattr(change.settings, name, getattr(view.settings, name))
                layout_changed = any(
                    getattr(change.settings, name)
                    != (
                        getattr(view.settings, name)
                        if view.settings
                        else PersonalSettings.model_fields[name].get_default(call_default_factory=True)
                    )
                    for name in LAYOUT_FIELDS
                )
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
            return view, changed, layout_changed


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
    # Previous executables reject unknown appearance fields. Keep newer
    # preferences alongside settings, under the same transaction and revision.
    key = identity.workspace_id, identity.user_id
    data = view.model_dump(exclude={"settings": LAYOUT_FIELDS})
    stored = db.execute(
        sql + " INTO appearance VALUES(?,?,?)",
        (*key, json.dumps({**data, "statusFieldsVersion": 2})),
    ).rowcount
    if stored and view.settings:
        db.execute(
            "INSERT OR REPLACE INTO session_menus(workspace,user,shortcuts,action_order) VALUES(?,?,?,?)",
            (*key, json.dumps(view.settings.sessionMenuActions), json.dumps(view.settings.sessionMenuOrder)),
        )
        db.execute(
            "INSERT OR REPLACE INTO plan_preferences(workspace,user,stage_order) VALUES(?,?,?)",
            (*key, view.settings.planStageOrder),
        )
        db.execute(
            "INSERT OR REPLACE INTO chat_controls(workspace,user,swipe_left,buttons) VALUES(?,?,?,?)",
            (*key, view.settings.chatSwipeLeft, json.dumps(view.settings.chatButtons)),
        )
    return stored


def read_appearance(db, database, identity, *, import_legacy=False):
    """Read inside the caller's transaction, including when checking a reading-position write."""
    key = (identity.workspace_id, identity.user_id)
    row = db.execute(
        """SELECT a.data, m.shortcuts, m.action_order, p.stage_order, c.swipe_left, c.buttons FROM appearance a
           LEFT JOIN session_menus m USING (workspace,user)
           LEFT JOIN plan_preferences p USING (workspace,user)
           LEFT JOIN chat_controls c USING (workspace,user) WHERE a.workspace=? AND a.user=?""",
        key,
    ).fetchone()
    try:
        if row:
            data = json.loads(row[0])
        else:
            scope = "\0".join((database.name, *key))
            name = "appearance-" + sha256(scope.encode()).hexdigest() + ".json"
            data = read(database.parent, name)
        if not isinstance(data, dict) or (row and not data):
            raise ValueError("Invalid appearance")
        if row and isinstance(data.get("settings"), dict):
            if row[1] is not None:
                data["settings"].update(
                    sessionMenuActions=json.loads(row[1]), sessionMenuOrder=json.loads(row[2])
                )
            if row[3] is not None:
                data["settings"]["planStageOrder"] = row[3]
            if row[4] is not None:
                data["settings"].update(chatSwipeLeft=row[4], chatButtons=json.loads(row[5]))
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
