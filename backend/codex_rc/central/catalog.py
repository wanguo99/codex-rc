"""Read-only Codex views scoped to the owner, verified target and connection epoch."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import PurePosixPath
from time import monotonic
from ..monitor import EventHealth, EVENT_STALL_SECONDS
import hmac
import json
from base64 import urlsafe_b64encode
from contextlib import asynccontextmanager

from anyio import move_on_after
from fastapi import HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from .schemas import StrictBody
from .live_transcript import live_patch, live_projection, subscription_message
from ..domain import StaleScope, Conflict, ThreadState
from ..rpc import RpcError
from ..workspaces import Workspaces, windows_workspace
from ..schemas import (
    ActivityPage,
    HistorySearchPage,
    AccountResponse,
    UsageResponse,
    ScanResponse,
    SettingsResponse,
    ChildrenResponse,
    GoalResponse,
    PermissionProfilesResponse,
    ThreadSummary,
    ItemContentResponse,
    ModelsResponse,
    LimitsResponse,
    SavedPage,
    TranscriptPage,
)


class TargetReadUnavailable(HTTPException):
    def __init__(self):
        super().__init__(503, "暂时无法读取此环境的 Codex 数据。")


class TargetPage(SavedPage):
    targetId: str
    epoch: str
    loadedIds: list[str]
    loadedComplete: bool


class CatalogGroup(BaseModel):
    targetId: str
    label: str
    page: TargetPage | None
    available: bool


class DirectoryCandidates(BaseModel):
    targetId: str
    epoch: str
    paths: list[str]
    nextCursor: str | None


class CatalogView(BaseModel):
    items: list[CatalogGroup]


class PendingThreadSummary(BaseModel):
    threadId: str
    title: str
    pendingKeys: list[str]
    pendingCount: int
    pendingUncertain: bool
    attached: bool
    blockingAttention: bool | None


class PendingIndex(BaseModel):
    targetId: str
    epoch: str
    revision: int
    complete: bool
    items: list[PendingThreadSummary]


class TargetTranscript(TranscriptPage):
    targetId: str
    threadId: str
    epoch: str


class TargetDetails(BaseModel):
    targetId: str
    threadId: str
    epoch: str
    thread: ThreadSummary
    children: ChildrenResponse | None
    goal: GoalResponse | None


class HistorySearchBody(StrictBody):
    query: str = Field(min_length=1, max_length=300)
    cursor: str | None = Field(None, max_length=16384)
    archived: bool = False


class TargetSettings(SettingsResponse):
    permissionProfile: str | None
    targetId: str
    threadId: str
    epoch: str


class TargetScan(ScanResponse):
    targetId: str
    epoch: str


class ScopedCursor:
    def __init__(self, key, context):
        self.key = key
        self.context = context

    def sign(self, value):
        encoded = json.dumps(["catalog-v2", *self.context, value], separators=(",", ":")).encode()
        return urlsafe_b64encode(hmac.digest(self.key, encoded, hashlib.sha256)).decode().rstrip("=")

    def unpack(self, token):
        if token is None:
            return None
        signature, _, upstream = token.partition(".")
        if (
            not upstream
            or len(upstream) > 4096
            or not signature.isascii()
            or not hmac.compare_digest(signature, self.sign(upstream))
        ):
            raise Conflict("分页已失效，请重新打开当前环境。")
        return upstream

    def pack(self, value):
        if value is None:
            return None
        if not isinstance(value, str) or not 0 < len(value) <= 4096:
            raise Conflict("Codex 返回了无效的分页游标。")
        return self.sign(value) + "." + value


def install_catalog_routes(app, connections, require, key):
    budget = app.state.read_budget

    @asynccontextmanager
    async def read(owner, target):
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target)
        budget.acquire(owner.user_id, target)
        try:
            entry = connections.reader(owner, target)
            epoch = entry.manager.epoch
            async with asyncio.timeout(25):
                yield entry
            if connections.reader(owner, target) is not entry or entry.manager.epoch != epoch:
                raise StaleScope("连接已变化，请刷新。")
        except StaleScope:
            raise
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except (ConnectionError, TimeoutError, RpcError):
            raise TargetReadUnavailable() from None
        finally:
            budget.release(owner.user_id, target)

    in_flight = {}
    readers = {}

    async def page(owner, target, cursor, search, archived):
        async with read(owner, target) as entry:
            manager = entry.manager
            scope = (
                owner.workspace_id,
                owner.user_id,
                target,
                manager.epoch,
                manager.revision,
                cursor,
                search,
                archived,
            )
            task = in_flight.get(scope)
            if task is None:
                task = asyncio.create_task(project(entry, owner, target, cursor, search, archived))
                in_flight[scope] = task
            # Each reader retains its own authorization, read budget and deadline.
            # When the last reader leaves, stop any remaining native reads.
            readers[task] = readers.get(task, 0) + 1
            try:
                return await asyncio.shield(task)
            finally:
                readers[task] -= 1
                if not readers[task]:
                    del readers[task]
                    in_flight.pop(scope, None)
                    if not task.done():
                        task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

    async def project(entry, owner, target, cursor, search, archived):
        m = entry.manager
        scoped = ScopedCursor(
            key, (owner.workspace_id, owner.user_id, target, m.epoch, "threads", search, archived)
        )
        data = await m.saved_threads(scoped.unpack(cursor), search, archived=archived, catalog=True)
        created = set()
        if not archived and cursor is None:
            existing = {row["id"] for row in data["threads"]}
            needle = search.casefold()
            fresh = sorted(
                (m.states[ident].summary() for ident in m.created_here if m.current_created(ident)),
                key=lambda row: (-row["updatedAt"], row["id"]),
            )
            for row in fresh[:100]:
                if needle and needle not in row["title"].casefold() and needle != row["id"].casefold():
                    continue
                if row["id"] not in existing:
                    data["threads"].insert(0, row)
                    created.add(row["id"])
        # Status in the indexed historical catalog alone cannot establish
        # liveness. Intersect the loaded IDs with this owner's returned page.
        eligible = {row["id"] for row in data["threads"]}
        loaded = set(created)
        anchor = None
        seen = set()
        for _ in range(16):
            if archived or not eligible - loaded:
                break
            live = await entry.rpc.call("thread/loaded/list", {"cursor": anchor, "limit": 100})
            ids = live.get("data")
            if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
                raise Conflict("活动会话目录异常。")
            loaded.update(eligible.intersection(ids))
            anchor = live.get("nextCursor")
            if not anchor:
                break
            if anchor in seen:
                raise Conflict("活动会话分页异常。")
            seen.add(anchor)
        for row in data["threads"]:
            if row["id"] not in loaded:
                continue
            try:
                result = await entry.rpc.call("thread/read", {"threadId": row["id"], "includeTurns": False})
            except RpcError:
                continue
            meta = result.get("thread", {})
            if meta.get("id") == row["id"] and m.eligible(meta):
                snapshot = ThreadState(row["id"], meta).summary()
                for field in ("status", "flags", "needsAttention", "model", "modelProvider"):
                    row[field] = snapshot[field]
                attached = m.states.get(row["id"])
                if attached and attached.attached and snapshot["status"] != "notLoaded":
                    # The verified live request lifecycle overrides the
                    # passive catalog; native status flags can lag a reply.
                    live = attached.summary()
                    for field in (
                        "pendingCount",
                        "pendingKeys",
                        "pendingUncertain",
                        "attached",
                        "model",
                        "modelProvider",
                        "reasoningEffort",
                        "serviceTier",
                        "permissionProfile",
                        "actualModel",
                        "tokenUsage",
                        "contextRemainingPercent",
                        "lastMessageAt",
                        "lastInputAt",
                        "lastMessage",
                        "lastAgentVersion",
                    ):
                        row[field] = live[field]
                    row["needsAttention"] = snapshot["needsAttention"] or live["needsAttention"]
                if snapshot["status"] == "notLoaded":
                    loaded.discard(row["id"])
        return {
            **data,
            "targetId": target,
            "epoch": m.epoch,
            "nextCursor": scoped.pack(data["nextCursor"]),
            "loadedIds": sorted(loaded),
            "loadedComplete": not anchor or eligible.issubset(loaded),
        }

    @app.get("/api/v2/targets/{target_id}/threads", response_model=TargetPage)
    async def threads(
        target_id: str,
        request: Request,
        cursor: str | None = Query(None, max_length=4200),
        search: str = Query("", max_length=160),
        archived: bool = False,
    ):
        return await page(require(request), target_id, cursor, search.strip(), archived)

    @app.get("/api/v2/targets/{target_id}/pending", response_model=PendingIndex)
    async def pending_index(target_id: str, request: Request):
        """Read the synchronized activity index independently of catalog queries."""
        async with read(require(request), target_id) as entry:
            manager = entry.manager
            snapshot = manager.state()
            items = []
            for summary in snapshot["threads"]:
                ident = summary["id"]
                state = manager.states.get(ident)
                if (
                    state is None
                    or ident not in manager.verified
                    or not manager.eligible(state.metadata)
                    or state.metadata.get("ephemeral")
                    or not (
                        summary["needsAttention"] or summary["pendingCount"] or summary["pendingUncertain"]
                    )
                ):
                    continue
                items.append(
                    {
                        "threadId": ident,
                        "title": summary["title"],
                        "pendingKeys": summary["pendingKeys"],
                        "pendingCount": summary["pendingCount"],
                        "pendingUncertain": summary["pendingUncertain"],
                        "attached": summary["attached"],
                        "blockingAttention": summary["blockingAttention"],
                    }
                )
            return {
                "targetId": target_id,
                "epoch": manager.epoch,
                "revision": manager.last_seq,
                "complete": bool(snapshot["connected"]),
                "items": items,
            }

    @app.get("/api/v2/threads", response_model=CatalogView)
    async def all_threads(request: Request, search: str = Query("", max_length=160), archived: bool = False):
        owner = require(request)
        targets = [
            t
            for t in connections.target_views(owner)
            if t["manageable"] and t["id"] in connections.active and connections.active[t["id"]].online
        ]

        async def group(t):
            try:
                result = await page(owner, t["id"], None, search.strip(), archived)
            except HTTPException:
                result = None
            except (KeyError, PermissionError):
                return None
            return {"targetId": t["id"], "label": t["label"], "available": result is not None, "page": result}

        groups = await asyncio.gather(*(group(t) for t in targets))
        # Another target can be revoked while a slower peer finishes.
        result = []
        for item in groups:
            if not item:
                continue
            try:
                current = connections.reader(owner, item["targetId"])
            except (KeyError, Conflict, PermissionError):
                continue
            if not item["page"] or current.manager.epoch == item["page"]["epoch"]:
                result.append(item)
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
        return {"items": result}

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/transcript", response_model=TargetTranscript)
    async def transcript(
        target_id: str,
        thread_id: str,
        request: Request,
        archived: bool = False,
        cursor: str | None = Query(None, max_length=4200),
    ):
        owner = require(request)
        async with read(owner, target_id) as entry:
            m = entry.manager
            scoped = ScopedCursor(
                key,
                (owner.workspace_id, owner.user_id, target_id, m.epoch, "transcript", thread_id, archived),
            )
            result = await m.transcript(thread_id, scoped.unpack(cursor), view="messages", archived=archived)
            return {
                **result,
                "epoch": m.epoch,
                "targetId": target_id,
                "threadId": thread_id,
                "nextCursor": scoped.pack(result["nextCursor"]),
            }

    @app.get(
        "/api/v2/targets/{target_id}/threads/{thread_id}/turns/{turn_id}/activity",
        response_model=ActivityPage,
    )
    async def activity(
        target_id: str,
        thread_id: str,
        turn_id: str,
        request: Request,
        archived: bool = False,
        cursor: str | None = Query(None, max_length=4200),
        limit: int = Query(30, ge=1, le=50),
    ):
        owner = require(request)
        async with read(owner, target_id) as entry:
            m = entry.manager
            scoped = ScopedCursor(
                key,
                (
                    owner.workspace_id,
                    owner.user_id,
                    target_id,
                    m.epoch,
                    "activity",
                    thread_id,
                    turn_id,
                    archived,
                ),
            )
            result = await m.turn_activity(
                thread_id, turn_id, scoped.unpack(cursor), limit, archived=archived
            )
            return {**result, "nextCursor": scoped.pack(result["nextCursor"])}

    @app.get(
        "/api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}", response_model=ItemContentResponse
    )
    async def item(
        target_id: str,
        thread_id: str,
        item_id: str,
        request: Request,
        turnId: str = Query(min_length=1, max_length=128),
        archived: bool = False,
        field: str = Query(default="text", pattern="^(text|output)$"),
        offset: int = Query(0, ge=0, le=10000000),
    ):
        async with read(require(request), target_id) as entry:
            return await entry.manager.item_content(
                thread_id, turnId, item_id, field, offset, archived=archived
            )

    @app.post(
        "/api/v2/targets/{target_id}/threads/{thread_id}/history-search", response_model=HistorySearchPage
    )
    async def history_search(target_id: str, thread_id: str, body: HistorySearchBody, request: Request):
        async with read(require(request), target_id) as entry:
            return await entry.search.page(thread_id, body.query, body.cursor, archived=body.archived)

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/settings", response_model=TargetSettings)
    async def read_settings(target_id: str, thread_id: str, request: Request, archived: bool = False):
        async with read(require(request), target_id) as entry:
            scope = await entry.manager.read_scope(thread_id, archived=archived)
            entry.manager.validate_read(scope)
            summary = scope.state.summary()
            return {
                "targetId": target_id,
                "threadId": thread_id,
                "epoch": scope.epoch,
                **{
                    k: summary.get(k)
                    for k in (
                        "model",
                        "modelProvider",
                        "reasoningEffort",
                        "serviceTier",
                        "actualModel",
                        "permissionProfile",
                    )
                },
            }

    @app.post("/api/v2/targets/{target_id}/scan", response_model=TargetScan)
    async def scan(target_id: str, request: Request):
        async with read(require(request), target_id) as entry:
            return {"targetId": target_id, "epoch": entry.manager.epoch, **await entry.manager.scan()}

    @app.get("/api/v2/targets/{target_id}/directories", response_model=DirectoryCandidates)
    async def directories(
        target_id: str, request: Request, cursor: str | None = Query(None, max_length=4200)
    ):
        owner = require(request)
        async with read(owner, target_id) as entry:
            m = entry.manager
            scoped = ScopedCursor(key, (owner.workspace_id, owner.user_id, target_id, m.epoch, "directories"))
            result = await m.saved_threads(scoped.unpack(cursor), "", catalog=True)

            def workspace_path(cwd):
                return (
                    windows_workspace(cwd)
                    if entry.windows
                    else bool(cwd and PurePosixPath(cwd).is_absolute())
                )

            paths = {row["cwd"] for row in result["threads"] if workspace_path(row.get("cwd"))}
            if cursor is None:
                paths.update(
                    m.states[ident].metadata["cwd"]
                    for ident in m.created_here
                    if m.current_created(ident) and workspace_path(m.states[ident].metadata.get("cwd"))
                )
            return {
                "targetId": target_id,
                "epoch": m.epoch,
                "paths": sorted(paths),
                "nextCursor": scoped.pack(result["nextCursor"]),
            }

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/models", response_model=ModelsResponse)
    async def models(target_id: str, thread_id: str, request: Request, archived: bool = False):
        async with read(require(request), target_id) as entry:
            scope = await entry.manager.read_scope(thread_id, archived=archived)
            result = await entry.usage.provider_models(scope.state.metadata.get("modelProvider"))
            entry.manager.validate_read(scope)
            return result

    @app.get(
        "/api/v2/targets/{target_id}/threads/{thread_id}/permission-profiles",
        response_model=PermissionProfilesResponse,
    )
    async def profiles(target_id: str, thread_id: str, request: Request):
        async with read(require(request), target_id) as entry:
            scope = await entry.manager.read_scope(thread_id)
            if not scope.live or not scope.state.attached:
                raise Conflict("请先接入此会话。")
            result = await entry.usage.permission_profiles(thread_id)
            entry.manager.validate_read(scope)
            return result

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/details", response_model=TargetDetails)
    async def details(target_id: str, thread_id: str, request: Request, archived: bool = False):
        async with read(require(request), target_id) as entry:
            m = entry.manager
            scope = await m.read_scope(thread_id, archived=archived)
            children, goal = None, None
            if scope.live and scope.state.attached:
                service = Workspaces(m)
                try:
                    children = await service.children(thread_id)
                except RpcError:
                    pass
                try:
                    goal = await service.goal(thread_id)
                except RpcError:
                    pass
            m.validate_read(scope)
            return {
                "targetId": target_id,
                "threadId": thread_id,
                "epoch": m.epoch,
                "thread": scope.state.summary(),
                "children": children,
                "goal": goal,
            }

    @app.get("/api/v2/targets/{target_id}/account", response_model=AccountResponse)
    async def account(target_id: str, request: Request):
        async with read(require(request), target_id) as entry:
            return await entry.usage.account()

    @app.get("/api/v2/targets/{target_id}/account/usage", response_model=UsageResponse)
    async def account_usage(target_id: str, request: Request):
        async with read(require(request), target_id) as entry:
            return await entry.usage.activity()

    @app.get("/api/v2/targets/{target_id}/limits", response_model=LimitsResponse)
    async def limits(target_id: str, request: Request):
        async with read(require(request), target_id) as entry:
            return await entry.usage.limits()


class OwnerEvents:
    """Coalesce native version changes once per active owner and workspace."""

    def __init__(self, connections, owner):
        self.connections = connections
        self.owner = (owner.user_id, owner.workspace_id)
        self.listeners = set()
        self.ready = asyncio.Event()
        self.changed = asyncio.Queue(maxsize=1)
        self.versions = {}
        self.auto_attach = False
        self.last_tick = monotonic()
        self.task = asyncio.create_task(self.run())

    async def run(self):
        subscribed = set()
        scans = {}
        try:
            while True:
                entries = [
                    entry
                    for entry in self.connections.active.values()
                    if (entry.owner.user_id, entry.owner.workspace_id) == self.owner
                    and entry.online
                    and entry.manager.synchronized
                    and not entry.rpc.closed.is_set()
                ]
                managers = {entry.manager for entry in entries}
                # Only an authenticated, device-bound workbench enables automatic
                # subscription. The existing manager scan verifies account and
                # loaded membership before attaching; history remains read-only.
                wanted = {entry.target: entry for entry in entries if self.auto_attach and not entry.local}
                for target, (entry, task) in list(scans.items()):
                    if wanted.get(target) is not entry:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                        del scans[target]
                for target, entry in wanted.items():
                    if target not in scans:
                        scans[target] = (entry, asyncio.create_task(self.connections.scan_loaded(entry)))
                for m in subscribed - managers:
                    m.watchers.discard(self.changed)
                for m in managers - subscribed:
                    m.watchers.add(self.changed)
                subscribed = managers
                self.versions = {
                    entry.target: {
                        "epoch": entry.manager.epoch,
                        "revision": entry.manager.last_control_seq,
                        "catalogRevision": entry.manager.catalog_revision,
                        "preferencesRevision": entry.manager.preferences_revision,
                    }
                    for entry in entries
                }
                self.last_tick = monotonic()
                self.ready.set()
                for listener in self.listeners:
                    listener.set()
                try:
                    async with asyncio.timeout(2):
                        await self.changed.get()
                    await asyncio.sleep(0.1)
                except TimeoutError:
                    pass
        finally:
            for m in subscribed:
                m.watchers.discard(self.changed)
            for _, task in scans.values():
                task.cancel()
            await asyncio.gather(*(task for _, task in scans.values()), return_exceptions=True)


def install_catalog_events(app, connections, auth, origins, directory):
    """Coalesced target invalidations. Browser reads each private HTTP view afresh."""
    feeds = {}
    watchers = {}
    user_watchers = {}
    app.state.central_user_watchers = user_watchers
    health = EventHealth()

    def observe():
        entries = list(connections.active.values())
        online = sum(e.online and e.manager.synchronized and not e.rpc.closed.is_set() for e in entries)
        connecting = sum(not e.online and not e.rpc.closed.is_set() for e in entries)
        return {
            **health.summary(),
            "onlineTargets": online,
            "connectingTargets": connecting,
            "degradedTargets": len(entries) - online - connecting,
            "stalledFeeds": sum(
                f.task.done() or monotonic() - f.last_tick > EVENT_STALL_SECONDS for f in feeds.values()
            ),
            "inFlightReads": sum(app.state.read_budget.owners.values()),
        }

    app.state.operational_counts = observe

    @app.websocket("/api/v2/events")
    async def events(ws: WebSocket):
        from .tab_sessions import session_token, tab_slot

        token = session_token(ws)
        owner = auth.identity(token)
        if ws.headers.get("origin") not in origins or not owner or auth.requires_password_change(owner):
            await ws.close(code=1008)
            return
        device = owner.device_id
        protocols = ws.scope.get("subprotocols", [])
        if (tab_slot(ws) or protocols) and protocols != ["codex-rc-v2", "device." + device]:
            await ws.close(code=1008)
            return
        user_id = owner.user_id
        if (
            sum(watchers.values()) >= 64
            or watchers.get(device, 0) >= 4
            or user_watchers.get(user_id, 0) >= 12
        ):
            await ws.close(code=1013)
            return
        watchers[device] = watchers.get(device, 0) + 1
        user_watchers[user_id] = user_watchers.get(user_id, 0) + 1
        group = (user_id, owner.workspace_id)
        feed = feeds.get(group)
        if feed is None:
            feed = feeds[group] = OwnerEvents(connections, owner)
        wake = asyncio.Event()
        feed.listeners.add(wake)
        incoming = waiting = None
        stream = health.opened()
        try:
            await ws.accept(subprotocol="codex-rc-v2" if protocols else None)
            if protocols:
                connections.restore_after_login(owner, directory, saved_restore=True)
                feed.auto_attach = True
            incoming = asyncio.create_task(ws.receive())
            previous = None
            subscription = None
            previous_live = None
            await feed.ready.wait()
            while True:
                current_identity = auth.identity(token)
                if not current_identity or auth.requires_password_change(current_identity):
                    await ws.close(code=1008)
                    break
                current = {}
                # Shared versions contain no private transcript. Recheck object and device
                # authorization on this stream immediately before each delivery.
                with connections.registry.repo.db() as db:
                    connections.registry.require_active(db, current_identity)
                    for target, version in feed.versions.items():
                        entry = connections.active.get(target)
                        if (
                            not entry
                            or not entry.online
                            or entry.manager.epoch != version["epoch"]
                            or not entry.manager.synchronized
                            or entry.rpc.closed.is_set()
                        ):
                            continue
                        try:
                            connections.registry.owned(db, current_identity, target)
                            connections.permitted(entry)
                        except (PermissionError, KeyError):
                            continue
                        current[target] = version
                if current != previous:
                    async with asyncio.timeout(5):
                        await ws.send_json(
                            {
                                "type": "targets.changed",
                                "targets": current,
                                **({"schemaVersion": 2} if protocols else {}),
                            }
                        )
                    previous = current
                if subscription is not None and subscription[1] is not None:
                    number, scope = subscription
                    # This is the only transcript scope on this device-bound
                    # stream. Recheck identity and target immediately before
                    # reading cached text, independently of shared metadata.
                    latest_identity = auth.identity(token)
                    if (
                        not latest_identity
                        or latest_identity != current_identity
                        or auth.requires_password_change(latest_identity)
                    ):
                        await ws.close(code=1008)
                        break
                    projection = []
                    target = scope["target"]
                    if current.get(target, {}).get("epoch") == scope["epoch"]:
                        try:
                            entry = connections.reader(latest_identity, target)
                            if entry.manager.epoch == scope["epoch"]:
                                projection = live_projection(entry.manager, scope["threadId"])
                        except (PermissionError, KeyError, Conflict):
                            pass
                    patch = live_patch(previous_live, projection)
                    if patch is not None:
                        async with asyncio.timeout(5):
                            await ws.send_json(
                                {
                                    "type": "transcript.live",
                                    "schemaVersion": 2,
                                    "subscription": number,
                                    "targetId": target,
                                    "epoch": scope["epoch"],
                                    "threadId": scope["threadId"],
                                    **patch,
                                }
                            )
                        previous_live = projection
                health.progress(stream)
                waiting = asyncio.create_task(wake.wait())
                done, _ = await asyncio.wait(
                    {incoming, waiting}, timeout=2, return_when=asyncio.FIRST_COMPLETED
                )
                waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
                waiting = None
                wake.clear()
                if incoming in done:
                    message = incoming.result()
                    if message.get("type") == "websocket.disconnect" or not protocols:
                        break
                    try:
                        next_subscription = subscription_message(message.get("text"))
                        auth.limit(current_identity)
                    except HTTPException:
                        await ws.close(code=1013)
                        break
                    except (ValueError, TypeError):
                        await ws.close(code=1008)
                        break
                    subscription = next_subscription
                    previous_live = None
                    incoming = asyncio.create_task(ws.receive())
        except PermissionError:
            await ws.close(code=1008)
        except (TimeoutError, OSError):
            health.send_failures += 1
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            health.closed(stream)
            tasks = [task for task in (waiting, incoming) if task is not None]
            feed.listeners.discard(wake)
            if not feed.listeners:
                feeds.pop(group, None)
                tasks.append(feed.task)
            watchers[device] -= 1
            if not watchers[device]:
                del watchers[device]
            user_watchers[user_id] -= 1
            if not user_watchers[user_id]:
                del user_watchers[user_id]
            # Release registrations before awaiting cancelled tasks, including when
            # the server cancels this WebSocket as it is disconnecting.
            for task in tasks:
                task.cancel()
            with move_on_after(2, shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)
