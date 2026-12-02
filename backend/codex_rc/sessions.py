from __future__ import annotations

import asyncio
import hashlib
import logging
import random
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4
from typing import Any

from .rpc import AppServer, RpcError

log = logging.getLogger(__name__)
MAX_TURNS = 24
HISTORY_PAGE_SIZE = 20
SAVED_PAGE_SIZE = 40
SAVED_SOURCES = ["cli", "vscode", "exec", "appServer", "unknown"]
MAX_TEXT = 30000
APPROVALS = {"item/commandExecution/requestApproval", "item/fileChange/requestApproval"}
QUESTION = "item/tool/requestUserInput"
PERMISSION = "item/permissions/requestApproval"


class Conflict(Exception):
    pass


class UncertainOperation(ConnectionError):
    pass


def trim(value: Any, maximum: int = MAX_TEXT) -> str:
    return str(value or "")[:maximum]


def display_item(item: dict) -> dict | None:
    typ = item.get("type")
    base = {"id": item.get("id"), "type": typ, "status": item.get("status")}
    if not base["id"]:
        return None
    if typ == "userMessage":
        base["text"] = trim("\n".join(trim(c.get("text")) if c.get("type") == "text" else f"[{c.get('type', '附件')}]" for c in item.get("content", [])))
    elif typ in ("agentMessage", "plan"):
        base["text"] = trim(item.get("text"))
    elif typ == "commandExecution":
        base.update(text=trim(item.get("command"), 6000), output=trim(item.get("aggregatedOutput")), exitCode=item.get("exitCode"))
    elif typ == "fileChange":
        base["text"] = "\n".join(trim(c.get("path"), 1000) for c in item.get("changes", []))
        all_diffs = "\n".join(str(c.get("diff") or "") for c in item.get("changes", []))
        base["output"] = trim(all_diffs)
        base["truncated"] = len(all_diffs) > MAX_TEXT or any(len(str(c.get("path") or "")) > 1000 for c in item.get("changes", []))
    elif typ == "mcpToolCall":
        base["text"] = f"{trim(item.get('server'), 100)}/{trim(item.get('tool'), 100)}"
    else:
        return None
    return base


def display_turn(turn: dict) -> dict:
    items = [shown for item in turn.get("items", []) if (shown := display_item(item)) is not None]
    return {"id": turn["id"], "status": turn.get("status"), "startedAt": turn.get("startedAt"),
            "completedAt": turn.get("completedAt"), "items": items[-250:]}


@dataclass
class Pending:
    key: str
    request_id: str | int
    method: str
    params: dict
    submitted: bool = False
    operation_id: str | None = None

    def public(self) -> dict:
        p = self.params
        data = {"key": self.key, "method": self.method, "submitted": self.submitted,
                "title": "需要人工交互", "reason": trim(p.get("reason"), 4000), "options": []}
        if self.method in APPROVALS:
            data["title"] = "命令执行审批" if "commandExecution" in self.method else "文件修改审批"
            data["command"] = trim(p.get("command"), 6000)
            data["cwd"] = trim(p.get("cwd"), 1000)
            data["networkContext"] = p.get("networkApprovalContext")
            data["permissions"] = p.get("additionalPermissions")
            data["grantRoot"] = p.get("grantRoot")
            choices = p.get("availableDecisions")
            if choices is None:
                choices = ["accept", "acceptForSession", "decline", "cancel"]
            safe = {"accept", "acceptForSession", "decline", "cancel"}
            if p.get("kind") == "humanCommand":
                safe.discard("acceptForSession")
            data["options"] = [c for c in choices if isinstance(c, str) and c in safe]
            if self.method == "item/commandExecution/requestApproval" and (
                not p.get("command") or not p.get("cwd") or len(str(p.get("command"))) > 6000 or len(str(p.get("cwd"))) > 1000 or len(str(p.get("reason") or "")) > 4000
            ):
                data["contextIncomplete"] = True
                data["options"] = [c for c in data["options"] if c in {"decline", "cancel"}]
        elif self.method == QUESTION:
            data["title"] = "Codex 提问"
            data["questions"] = p.get("questions", [])
            data["blocking"] = p.get("isBlocking", True)
        elif self.method == PERMISSION:
            data.update(title="权限申请", permissions=p.get("permissions", {}), options=["accept", "decline"], cwd=trim(p.get("cwd"), 1000))
        else:
            data.update(title="请在原终端处理此请求", reason="当前版本不支持此类交互。不会自动批准或拒绝。")
        return data

    def response(self, choice: str | None, answers: dict[str, list[str]] | None) -> dict:
        if self.submitted:
            raise Conflict("请求已提交，等待 Codex 确认。")
        if self.method in APPROVALS:
            if choice not in self.public()["options"]:
                raise Conflict("该审批选项不可用。")
            return {"decision": choice}
        if self.method == PERMISSION:
            if choice not in ("accept", "decline"):
                raise Conflict("请选择允许本次或拒绝。")
            requested = self.params.get("permissions", {})
            allowed = {k: requested[k] for k in ("fileSystem", "network") if k in requested}
            return {"permissions": allowed if choice == "accept" else {}, "scope": "turn"}
        if self.method == QUESTION:
            questions = self.params.get("questions", [])
            if not isinstance(answers, dict) or set(answers) != {q["id"] for q in questions}:
                raise Conflict("请回答所有问题。")
            result = {}
            for q in questions:
                values = answers[q["id"]]
                if len(values) != 1 or not isinstance(values[0], str) or not values[0].strip() or len(values[0]) > 8000:
                    raise Conflict("每个问题需要一个有效答案。")
                opts = [o["label"] for o in q.get("options") or []]
                if opts and not q.get("isOther") and values[0] not in opts:
                    raise Conflict("答案不在选项中。")
                result[q["id"]] = {"answers": values}
            return {"answers": result}
        raise Conflict("此请求只能在原终端处理。")


@dataclass
class ThreadState:
    id: str
    metadata: dict
    attached: bool = False
    attach_retry: float = 0
    pending_uncertain: bool = False
    event_seq: int = 0
    settings: dict = field(default_factory=dict)
    token_usage: dict | None = None
    rerouted_model: str | None = None
    attach_note: str = ""
    active_turn: str | None = None
    turns: dict[str, dict] = field(default_factory=dict)
    pending: dict[str, Pending] = field(default_factory=dict)
    buffer: list[tuple[dict, int]] | None = None
    cursor: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def update_metadata(self, meta: dict) -> None:
        self.metadata = meta
        for key in ("model", "modelProvider"):
            if meta.get(key) is not None:
                self.settings[key] = meta[key]
        if "reasoningEffort" in meta:
            self.settings["effort"] = meta["reasoningEffort"]

    def summary(self) -> dict:
        m = self.metadata
        status = m.get("status") or {"type": "notLoaded"}
        flags = status.get("activeFlags", [])
        last_message = None
        last_agent_version = None
        activity_at = m.get("updatedAt") or 0
        for turn in reversed(list(self.turns.values())):
            activity_at = max(activity_at, turn.get("completedAt") or 0, turn.get("startedAt") or 0)
            for item in reversed(turn["items"]):
                if item["type"] not in ("userMessage", "agentMessage") or not item.get("text"):
                    continue
                if last_message is None:
                    last_message = {"role": "user" if item["type"] == "userMessage" else "agent",
                                    "preview": " ".join(item["text"].split())[:160]}
                if last_agent_version is None and item["type"] == "agentMessage":
                    # Stable across proxy restarts; browsers persist only a digest, not messages.
                    last_agent_version = hashlib.blake2s((item["id"] + "\0" + item["text"]).encode(), digest_size=12).hexdigest()
                if last_message is not None and last_agent_version is not None:
                    break
            if last_message is not None and last_agent_version is not None:
                break
        return {"id": self.id, "title": trim(m.get("name") or m.get("preview") or "新会话", 120),
                "cwd": trim(m.get("cwd"), 1000), "source": m.get("source") if isinstance(m.get("source"), str) else "custom", "model": self.settings.get("model", m.get("model")),
                "reasoningEffort": self.settings.get("effort", m.get("reasoningEffort")),
                "modelProvider": self.settings.get("modelProvider", m.get("modelProvider")),
                "serviceTier": self.settings.get("serviceTier"), "gitBranch": (m.get("gitInfo") or {}).get("branch"),
                "actualModel": self.rerouted_model, "tokenUsage": self.token_usage,
                "updatedAt": activity_at, "lastMessage": last_message, "lastAgentVersion": last_agent_version,
                "status": status.get("type"), "flags": flags,
                "pendingCount": len(self.pending), "needsAttention": bool(self.pending or flags or self.pending_uncertain), "pendingUncertain": self.pending_uncertain,
                "attached": self.attached, "attachNote": self.attach_note,
                "activeTurnId": self.active_turn, "canSend": m.get("canAcceptDirectInput") is True}

    def public_pending(self) -> list[dict]:
        pending = []
        for p in self.pending.values():
            data = p.public()
            if p.method == "item/fileChange/requestApproval":
                turn = self.turns.get(p.params.get("turnId"), {})
                item = next((i for i in turn.get("items", []) if i["id"] == p.params.get("itemId")), None)
                if item:
                    data["fileChanges"] = item.get("text", "")
                    data["diff"] = item.get("output", "")
                if not item or item.get("truncated") or not item.get("text") or not item.get("output"):
                    data["contextIncomplete"] = True
                    data["options"] = [c for c in data["options"] if c in {"decline", "cancel"}]
            pending.append(data)
        return pending

    def detail(self) -> dict:
        return self.summary() | {"turns": list(self.turns.values()), "pending": self.public_pending(), "historyCursor": self.cursor}

    def absorb_turn(self, turn: dict) -> None:
        ident = turn.get("id")
        if not ident:
            return
        existing = self.turns.setdefault(ident, {"id": ident, "status": "inProgress", "items": []})
        for k in ("status", "startedAt", "completedAt", "durationMs"):
            if k in turn:
                existing[k] = turn[k]
        for item in turn.get("items", []):
            shown = display_item(item)
            if shown:
                self.put_item(ident, shown)
        if turn.get("status") == "inProgress":
            self.active_turn = ident
        elif self.active_turn == ident:
            self.active_turn = None
        self.prune()

    def put_item(self, turn_id: str, item: dict) -> None:
        turn = self.turns.setdefault(turn_id, {"id": turn_id, "status": "inProgress", "items": []})
        items = turn["items"]
        for i, old in enumerate(items):
            if old["id"] == item["id"]:
                items[i] = item
                return
        items.append(item)
        if len(items) > 250:
            del items[:len(items)-250]

    def prune(self) -> None:
        while len(self.turns) > MAX_TURNS:
            first = next(iter(self.turns))
            if first == self.active_turn:
                break
            del self.turns[first]

    def hydrate(self, page: dict) -> None:
        self.turns.clear()
        self.active_turn = None
        for turn in reversed(page.get("data", [])):
            self.absorb_turn(turn)
        self.cursor = page.get("nextCursor")

    def apply(self, msg: dict) -> None:
        method, p = msg["method"], msg.get("params") or {}
        if "id" in msg:
            # Store only thread-scoped requests; never answer an unknown request automatically.
            if not any(x.request_id == msg["id"] for x in self.pending.values()):
                key = str(uuid4())
                self.pending[key] = Pending(key, msg["id"], method, p)
            return
        if method == "serverRequest/resolved":
            for key, req in list(self.pending.items()):
                if req.request_id == p.get("requestId"):
                    self.pending.pop(key, None)
        elif method == "thread/status/changed":
            self.metadata["status"] = p.get("status") or {"type": "notLoaded"}
        elif method in ("turn/started", "turn/completed"):
            turn = p.get("turn", {})
            self.absorb_turn(turn)
            if method == "turn/started":
                self.rerouted_model = None
                self.metadata["status"] = {"type": "active", "activeFlags": []}
        elif method in ("item/started", "item/completed"):
            item = display_item(p.get("item", {}))
            if item and p.get("turnId"):
                self.put_item(p["turnId"], item)
        elif method in ("item/agentMessage/delta", "item/plan/delta", "item/commandExecution/outputDelta"):
            ident, turn_id = p.get("itemId"), p.get("turnId")
            if not ident or not turn_id:
                return
            typ = {"item/agentMessage/delta": "agentMessage", "item/plan/delta": "plan", "item/commandExecution/outputDelta": "commandExecution"}[method]
            field_name = "output" if typ == "commandExecution" else "text"
            turn = self.turns.setdefault(turn_id, {"id": turn_id, "status": "inProgress", "items": []})
            item = next((x for x in turn["items"] if x["id"] == ident), {"id": ident, "type": typ, "text": "", "status": "inProgress"})
            item[field_name] = trim(item.get(field_name, "") + trim(p.get("delta")))
            self.put_item(turn_id, item)
        elif method == "thread/settings/updated":
            settings = p.get("threadSettings") or {}
            self.settings.update({k: settings[k] for k in ("model", "modelProvider", "effort", "serviceTier") if k in settings})
        elif method == "thread/tokenUsage/updated":
            usage = p.get("tokenUsage") or {}
            self.token_usage = {k: usage[k] for k in ("last", "total", "modelContextWindow") if k in usage}
        elif method == "model/rerouted":
            if p.get("turnId") == self.active_turn:
                self.rerouted_model = p.get("toModel")
        elif method == "thread/name/updated":
            self.metadata["name"] = p.get("threadName") or p.get("name")


class SessionManager:
    def __init__(self, socket: Path, allowlist: frozenset[str] = frozenset()):
        self.socket = socket
        self.allowlist = allowlist
        self.states: dict[str, ThreadState] = {}
        self.rpc: AppServer | None = None
        self.connected = False
        self.revision = 0
        self.watchers: set[asyncio.Queue] = set()
        self.task: asyncio.Task | None = None
        self.scan_lock = asyncio.Lock()
        self.epoch = str(uuid4())
        self.synchronized = False
        self.last_seq = 0
        self.usage_revision = 0
        self.removed_at: dict[str, int] = {}
        self.verified: set[str] = set()
        self.on_resolved = lambda operation_id: None
        self.on_disconnect = lambda: None

    def changed(self) -> None:
        self.revision += 1
        for q in self.watchers:
            if q.empty():
                q.put_nowait(self.revision)

    def allowed(self, ident: str) -> bool:
        return not self.allowlist or ident in self.allowlist

    def eligible(self, meta: dict) -> bool:
        source = meta.get("source")
        return (bool(meta.get("id")) and self.allowed(meta["id"]) and not meta.get("parentThreadId")
                and not meta.get("attachedToThreadId") and not (isinstance(source, dict) and "subAgent" in source))

    def state(self) -> dict:
        return {"connected": self.connected and self.synchronized, "revision": self.revision, "epoch": self.epoch, "usageRevision": self.usage_revision, "restricted": bool(self.allowlist),
                "threads": sorted((s.summary() for s in self.states.values()
                                   if s.metadata.get("status", {}).get("type") != "notLoaded"
                                   and (not self.connected or self.synchronized or s.id in self.verified)),
                                  key=lambda t: (not t["needsAttention"], -t["updatedAt"]))}

    def require(self, ident: str) -> ThreadState:
        s = self.states.get(ident)
        if s is None or not self.allowed(ident) or (self.connected and not self.synchronized and ident not in self.verified and isinstance(self.rpc, AppServer)):
            raise KeyError(ident)
        return s

    def event(self, msg: dict, seq: int) -> None:
        self.last_seq = max(self.last_seq, seq)
        p = msg.get("params") or {}
        if msg["method"] == "account/rateLimits/updated":
            self.usage_revision += 1
            self.changed()
            return
        if msg["method"] == "account/updated":
            self.epoch = str(uuid4())
            self.synchronized = False
            self.verified.clear()
            self.states.clear()
            self.removed_at.clear()
            self.on_disconnect()
            self.changed()
            return
        ident = p.get("threadId") or p.get("thread", {}).get("id")
        if not ident or not self.allowed(ident):
            return
        if msg["method"] == "thread/started" and ident in self.verified and self.eligible(p.get("thread", {})) and ident not in self.states:
            self.states[ident] = ThreadState(ident, p["thread"])
        s = self.states.get(ident)
        if msg["method"] in ("thread/closed", "thread/archived", "thread/deleted") or (msg["method"] == "thread/status/changed" and p.get("status", {}).get("type") == "notLoaded"):
            self.states.pop(ident, None)
            self.verified.discard(ident)
            self.removed_at[ident] = seq
            if len(self.removed_at) > 4096:
                self.removed_at.pop(next(iter(self.removed_at)))
            self.changed()
            return
        if s is None:
            return
        s.event_seq = max(s.event_seq, seq)
        if msg["method"] == "serverRequest/resolved":
            for req in s.pending.values():
                if req.request_id == p.get("requestId") and req.operation_id:
                    self.on_resolved(req.operation_id)
        if s.buffer is not None and "id" not in msg and msg["method"] != "serverRequest/resolved":
            s.buffer.append((msg, seq))
        else:
            s.apply(msg)
        self.changed()

    async def attach(self, s: ThreadState, *, strict: bool = False) -> None:
        if not self.rpc or self.states.get(s.id) is not s or s.attached or monotonic() < s.attach_retry:
            return
        s.attach_retry = monotonic() + 5
        s.buffer = []
        epoch = self.epoch
        try:
            # No model, cwd, sandbox or approval overrides.
            result, barrier = await self.rpc.request("thread/resume", {"threadId": s.id, "excludeTurns": True,
                "initialTurnsPage": {"limit": MAX_TURNS, "itemsView": "full", "sortDirection": "desc"}})
            if self.states.get(s.id) is not s or self.epoch != epoch:
                return
            if result["thread"].get("id") != s.id:
                raise Conflict("Codex 返回的会话 ID 不匹配，请刷新核对。")
            s.update_metadata(result["thread"])
            s.settings.update({k: result[k] for k in ("model", "modelProvider", "serviceTier") if k in result})
            if "reasoningEffort" in result:
                s.settings["effort"] = result["reasoningEffort"]
            page = result.get("initialTurnsPage")
            if page is None:
                page, barrier = await self.rpc.request("thread/turns/list", {"threadId": s.id, "limit": MAX_TURNS, "itemsView": "full", "sortDirection": "desc"})
            if self.states.get(s.id) is not s or self.epoch != epoch:
                return
            s.hydrate(page)
            s.pending_uncertain = False
            s.attached = True
            s.attach_note = ""
            # Resume's snapshot and response form an in-band barrier. Apply only later transcript events.
            for msg, seq in s.buffer or []:
                if seq > barrier:
                    s.apply(msg)
        except RpcError:
            # New threads may not have a persisted rollout yet. Keep discovery and retry without changing them.
            s.attach_note = "尚未能订阅实时记录；新会话首次消息落盘后会自动重试。"
            for msg, _ in s.buffer or []:
                s.apply(msg)
            if strict:
                raise
        finally:
            s.buffer = None
            self.changed()

    async def refresh(self) -> dict:
        rpc = self.ensure_connected()
        previous = dict(self.states)
        epoch = self.epoch
        starting_seq = self.last_seq
        ids: dict[str, None] = {}
        cursor = None
        cursors = set()
        while True:
            result = await rpc.call("thread/loaded/list", {"cursor": cursor, "limit": 100})
            ids.update(dict.fromkeys(i for i in result.get("data", []) if self.allowed(i)))
            cursor = result.get("nextCursor")
            if not cursor:
                break
            if cursor in cursors:
                raise Conflict("会话分页异常，请稍后重新扫描。")
            cursors.add(cursor)
        # Membership must be confirmed by the current-account catalog before exposing or attaching a loaded thread.
        verified = set()
        candidates = list(ids)
        for offset in range(0, len(candidates), 100):
            subset = candidates[offset:offset+100]
            params = self.saved_params()
            params.update(includedThreadIds=subset, limit=100)
            seen = set()
            while True:
                page = await rpc.call("thread/list", params)
                verified.update(t["id"] for t in page.get("data", []) if self.eligible(t) and t["id"] in subset)
                next_cursor = page.get("nextCursor")
                if not next_cursor:
                    break
                if next_cursor in seen:
                    raise Conflict("会话分页异常。")
                seen.add(next_cursor)
                params["cursor"] = next_cursor
        if self.epoch != epoch:
            raise Conflict("账户或连接已变化。")
        ids = {ident: None for ident in ids if ident in verified and self.removed_at.get(ident, 0) <= starting_seq}
        self.verified = set(ids)
        for ident in set(previous) - set(ids):
            # Do not discard a new session announced while scanning the snapshot.
            if self.states.get(ident) is previous[ident]:
                self.states.pop(ident, None)
                self.changed()
        unreadable = 0
        for ident in ids:
            try:
                data, barrier = await rpc.request("thread/read", {"threadId": ident, "includeTurns": False})
            except RpcError:
                unreadable += 1
                continue
            if self.epoch != epoch:
                raise Conflict("账户或连接已变化。")
            if self.removed_at.get(ident, 0) > starting_seq:
                continue
            meta = data["thread"]
            if meta.get("id") != ident or not self.eligible(meta) or meta.get("status", {}).get("type") == "notLoaded":
                if self.states.pop(ident, None) is not None:
                    self.changed()
                continue
            s = self.states.get(ident)
            if s is None:
                s = self.states[ident] = ThreadState(ident, meta)
                self.changed()
            elif s.metadata != meta and s.event_seq <= barrier:
                s.update_metadata(meta)
                self.changed()
        # Discover all metadata first so a slow/unavailable history does not hide later sessions.
        for s in list(self.states.values()):
            await self.attach(s)
        if self.epoch != epoch:
            raise Conflict("账户或连接已变化。")
        if not self.synchronized:
            self.synchronized = True
            self.changed()
        return {"total": len(self.states), "added": len(set(self.states) - set(previous)),
                "removed": len(set(previous) - set(self.states)), "unreadable": unreadable}

    async def scan(self) -> dict:
        """Serialize on-demand and automatic scans of the same shared daemon."""
        async with self.scan_lock:
            return await self.refresh()

    def saved_params(self, cursor: str | None = None, search: str = "", ident: str | None = None) -> dict:
        """Restrict persisted history at the server, not just in the browser."""
        params = {"cursor": cursor, "limit": SAVED_PAGE_SIZE, "archived": False,
                  "currentAccountOnly": True, "sortKey": "updated_at", "sortDirection": "desc",
                  "sourceKinds": SAVED_SOURCES, "modelProviders": []}
        if ident is not None:
            params["includedThreadIds"] = [ident]
        elif self.allowlist and len(self.allowlist) <= 100:
            params["includedThreadIds"] = sorted(self.allowlist)
        if search:
            params["searchTerm"] = search
        return params

    async def saved_threads(self, cursor: str | None, search: str, archived: bool = False) -> dict:
        rpc = self.ensure_connected()
        search = search.strip()
        exact_id = None
        try:
            if search and str(UUID(search)) == search.lower():
                exact_id = search.lower()
        except ValueError:
            pass
        if exact_id and not self.allowed(exact_id):
            return {"threads": [], "nextCursor": None}
        params = self.saved_params(cursor, "" if exact_id else search, exact_id)
        params["archived"] = archived
        epoch = self.epoch
        result = await rpc.call("thread/list", params)
        if epoch != self.epoch:
            raise Conflict("账户或连接已变化。")
        threads = []
        for meta in result.get("data", []):
            if (self.eligible(meta) and (exact_id is None or meta["id"] == exact_id) and not meta.get("ephemeral")
                    and (archived or meta.get("status", {}).get("type") == "notLoaded") and meta["id"] not in self.states):
                threads.append(ThreadState(meta["id"], meta).summary())
        return {"threads": threads, "nextCursor": result.get("nextCursor")}

    async def resume_saved(self, ident: str) -> dict:
        """Explicitly wake one saved thread, with no new turn or execution-policy overrides."""
        if not self.allowed(ident):
            raise KeyError(ident)
        async with self.scan_lock:
            rpc = self.ensure_connected()
            existing = self.states.get(ident)
            # Revalidate membership of this ID in the current account's non-archived saved threads.
            epoch = self.epoch
            result = await rpc.call("thread/list", self.saved_params(ident=ident))
            if epoch != self.epoch:
                raise Conflict("账户或连接已变化。")
            meta = next((t for t in result.get("data", []) if t.get("id") == ident and self.eligible(t)
                         and not t.get("ephemeral")), None)
            if meta is None:
                raise KeyError(ident)
            if existing and existing.attached and existing.metadata.get("status", {}).get("type") != "notLoaded":
                return {"thread": existing.summary()}
            self.verified.add(ident)
            s = existing or ThreadState(ident, meta)
            self.states[ident] = s
            s.attach_retry = 0
            try:
                await self.attach(s, strict=True)
                if not s.attached or self.states.get(ident) is not s or s.metadata.get("status", {}).get("type") == "notLoaded":
                    raise Conflict("会话尚未成功加载，请刷新状态后重试。")
                self.changed()
                return {"thread": s.summary()}
            except BaseException:
                # Do not leave a phantom live thread or automatically retry a user-initiated restore.
                if not existing and self.states.get(ident) is s and not s.attached:
                    self.states.pop(ident, None)
                    self.changed()
                raise

    async def run(self) -> None:
        delay = 1.0
        while True:
            self.epoch = str(uuid4())
            self.last_seq = 0
            self.removed_at.clear()
            self.verified.clear()
            self.synchronized = False
            self.rpc = AppServer(self.socket, self.event)
            try:
                await self.rpc.connect()
                self.connected = True
                self.changed()
                while not self.rpc.closed.is_set():
                    try:
                        await self.scan()
                    except Conflict:
                        # Initialization/account updates can invalidate a scan while it is in flight.
                        # Reconcile on the same connection instead of reconnecting into the same race.
                        self.synchronized = False
                        self.changed()
                        await asyncio.sleep(0.5)
                        continue
                    delay = 1.0
                    try:
                        await asyncio.wait_for(self.rpc.closed.wait(), 2)
                    except TimeoutError:
                        pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("App Server sync failed (%s); retrying", type(exc).__name__)
            finally:
                self.connected = False
                self.synchronized = False
                self.on_disconnect()
                for s in self.states.values():
                    s.attached = False
                    s.attach_retry = 0
                    s.pending_uncertain = bool(s.pending_uncertain or s.pending or s.metadata.get("status", {}).get("activeFlags"))
                    s.pending.clear()
                    s.event_seq = 0
                self.changed()
                await self.rpc.close()
                self.rpc = None
            await asyncio.sleep(delay + random.uniform(0, 0.5))
            delay = min(30, delay * 2)

    def ensure_connected(self) -> AppServer:
        if not self.connected or not self.rpc or (isinstance(self.rpc, AppServer) and self.rpc.closed.is_set()):
            raise Conflict("Codex 后台未连接，请稍后重试。")
        return self.rpc

    async def history(self, ident: str, cursor: str | None) -> dict:
        """Read-only pagination, always scoped to an already discovered live thread."""
        self.require(ident)
        rpc = self.ensure_connected()
        epoch = self.epoch
        async def page(anchor: str | None, limit: int) -> dict:
            return await rpc.call("thread/turns/list", {"threadId": ident, "cursor": anchor, "limit": limit,
                                                       "itemsView": "full", "sortDirection": "desc"})
        if cursor is None:
            # Rebase the first older page on today's newest turns, rather than a possibly stale
            # cursor from the initial attachment before additional live turns arrived.
            latest = await page(None, MAX_TURNS)
            entries = latest.get("data", [])
            next_cursor = latest.get("nextCursor")
            if next_cursor:
                older = await page(next_cursor, HISTORY_PAGE_SIZE)
                entries = entries + older.get("data", [])
                next_cursor = older.get("nextCursor")
        else:
            older = await page(cursor, HISTORY_PAGE_SIZE)
            entries, next_cursor = older.get("data", []), older.get("nextCursor")
        # Keep chronological order and tolerate a repeated anchor item.
        if epoch != self.epoch or ident not in self.states:
            raise Conflict("会话状态已变化。")
        normalized = {turn["id"]: display_turn(turn) for turn in reversed(entries)}
        return {"turns": list(normalized.values()), "nextCursor": next_cursor}

    async def send_message(self, ident: str, text: str, expected: str | None, operation_id: str | None = None) -> dict:
        s = self.require(ident)
        async with s.lock:
            rpc = self.ensure_connected()
            if s.pending or s.pending_uncertain or not s.attached:
                raise Conflict("请先处理待交互请求。")
            epoch = self.epoch
            meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}))["thread"]
            if epoch != self.epoch or self.states.get(ident) is not s or s.pending or s.pending_uncertain:
                raise Conflict("会话状态已变化。")
            if not self.eligible(meta) or meta.get("canAcceptDirectInput") is not True:
                raise Conflict("当前会话不接受直接输入。")
            status = meta.get("status", {}).get("type")
            if meta.get("status", {}).get("activeFlags"):
                raise Conflict("请先处理待交互请求。")
            if status == "idle" and expected is None:
                result = await rpc.call("turn/start", {"threadId": ident, "input": [{"type": "text", "text": text}], "clientUserMessageId": operation_id or str(uuid4())})
                s.absorb_turn(result["turn"])
                s.metadata["status"] = {"type": "active", "activeFlags": []} if result["turn"].get("status") == "inProgress" else s.metadata.get("status")
            elif status == "active" and expected is not None and s.active_turn == expected:
                result = await rpc.call("turn/steer", {"threadId": ident, "expectedTurnId": expected, "input": [{"type": "text", "text": text}], "clientUserMessageId": operation_id or str(uuid4())})
            else:
                raise Conflict("会话状态已变化，请刷新后再发送。")
            self.changed()
            return {"accepted": True}

    async def interrupt(self, ident: str, expected: str) -> None:
        s = self.require(ident)
        async with s.lock:
            rpc = self.ensure_connected()
            if self.states.get(ident) is not s or not s.attached or s.pending_uncertain or s.active_turn != expected:
                raise Conflict("当前任务已变化。")
            await rpc.call("turn/interrupt", {"threadId": ident, "turnId": expected})

    async def answer(self, ident: str, key: str, choice: str | None, answers: dict[str, list[str]] | None, operation_id: str | None = None) -> None:
        s = self.require(ident)
        async with s.lock:
            rpc = self.ensure_connected()
            req = s.pending.get(key)
            if req is None:
                raise Conflict("该请求已处理或已过期。")
            if self.states.get(ident) is not s or s.pending_uncertain or not s.attached:
                raise Conflict("会话正在重新同步，请稍后核对。")
            public = next(x for x in s.public_pending() if x["key"] == key)
            if choice is not None and choice not in public["options"]:
                raise Conflict("审批内容不完整或选项不可用，请在原终端处理。")
            payload = req.response(choice, answers)
            req.operation_id = operation_id
            req.submitted = True
            self.changed()
            try:
                await rpc.respond(req.request_id, payload)
            except Exception:
                # Never automatically retry a potentially delivered decision.
                raise UncertainOperation("响应发送状态未知，请等待重新连接或在终端核对。")
