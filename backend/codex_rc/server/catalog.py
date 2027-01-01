"""Codex views and workspace directory creation scoped to the owner, verified target and connection epoch."""

from __future__ import annotations

import asyncio
from pathlib import PurePosixPath
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, Field
from .schemas import StrictBody
from .scoped_cursor import ScopedCursor
from .directory_tree import CreateDirectoryBody, DirectoryTree, DirectoryTreeBody, DirectoryTreePage
from .goal_attachments import present_goal
from .history_channel import HistoryIdentityUnavailable
from .terminal_status import project_terminals
from .web_identity import authorized_session
from ..domain import StaleScope, Conflict, ThreadState
from ..http_contract import SessionRequired
from ..rpc import RpcError
from ..session_scan import InvalidNativeResponse, catalog_page, loaded_page, read_thread
from ..transport import TransportFailure
from ..workspaces import GoalChanged, Workspaces, windows_workspace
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
    MessageTimeResponse,
    ModelsResponse,
    LimitsResponse,
    SavedPage,
    TranscriptPage,
)


_READ_CHANNEL_FAILURES = {
    "ssh_socket_unavailable": "读取通道无法打开 Codex 控制套接字",
    "ssh_windows_proxy_unavailable": "读取通道无法打开 Codex 代理",
    "codex_handshake": "读取通道与 Codex 握手未完成",
    "history_channel_busy": "读取通道仍在释放",
}


class TargetReadUnavailable(HTTPException):
    def __init__(self, *, failure=None, resource=None):
        # Never pass native error text, arguments or target identifiers into the log.
        if isinstance(failure, TimeoutError):
            self.category, message = "timeout", "读取超时"
        elif isinstance(failure, RpcError) and failure.reason == "items_list_unavailable":
            self.category, message = "items_list_unavailable", "暂不支持按条分页读取"
        elif isinstance(failure, RpcError):
            self.category, message = "rpc", "暂时无法从 Codex 获取"
        elif isinstance(failure, InvalidNativeResponse):
            # An invalid page is a ConnectionError even if the SSH link is healthy.
            self.category, message = "invalid_response", "返回格式异常"
        elif isinstance(failure, HistoryIdentityUnavailable):
            self.category, message = "history_identity", "读取时未能核实 Codex 账号"
        elif isinstance(failure, TransportFailure) and failure.code in _READ_CHANNEL_FAILURES:
            self.category, message = failure.code, _READ_CHANNEL_FAILURES[failure.code]
        elif isinstance(failure, ConnectionError):
            self.category, message = "transport", "读取连接暂时不可用"
        else:
            self.category, message = "unavailable", "暂时无法读取"
        detail = f"{resource}{message}，请稍后重试。" if resource else "暂时无法读取此环境的 Codex 数据。"
        super().__init__(503, detail)


async def read_while_connected(request: Request, operation):
    """For bodyless GETs only. Release this reader when its browser moves on.

    Cancelling the waiter neither interrupts a Codex turn nor closes the shared
    transport. A coalesced page keeps its upstream task until its last reader leaves.
    """

    async def disconnected():
        while (await request.receive())["type"] != "http.disconnect":
            pass

    reader = asyncio.create_task(operation)
    watcher = asyncio.create_task(disconnected())
    try:
        await asyncio.wait((reader, watcher), return_when=asyncio.FIRST_COMPLETED)
        if reader.done():
            return reader.result()
        watcher.result()
        raise HTTPException(400, "读取连接已关闭。")
    finally:
        for task in (reader, watcher):
            if not task.done():
                task.cancel()
        await asyncio.gather(reader, watcher, return_exceptions=True)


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


class TargetMessageTime(MessageTimeResponse):
    targetId: str
    threadId: str
    epoch: str


class TargetTranscript(TranscriptPage):
    prefetchOlder: bool = False
    targetId: str
    threadId: str
    epoch: str


class PlanStep(BaseModel):
    step: str
    status: str


class TaskPlan(BaseModel):
    turnId: str
    steps: list[PlanStep]


class PlanProposal(BaseModel):
    text: str = Field(max_length=30_000)
    revision: str | None
    turnId: str
    itemId: str
    truncated: bool


class TargetCollaboration(BaseModel):
    targetId: str
    threadId: str
    epoch: str
    mode: Literal["plan", "default"] | None
    revision: str | None
    supported: bool


class TargetDetails(BaseModel):
    plan: TaskPlan | None = None
    lastPlan: TaskPlan | None = None
    planConfirmedAt: int | None = None
    lastPlanConfirmedAt: int | None = None
    planIssue: str | None = None
    proposal: PlanProposal | None = None
    proposalPending: bool = False
    adoptedProposal: PlanProposal | None = None
    targetId: str
    threadId: str
    epoch: str
    thread: ThreadSummary
    children: ChildrenResponse | None
    goal: GoalResponse | None


class HistorySearchBody(StrictBody):
    keywords: bool = False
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


def install_catalog_routes(
    app,
    connections,
    require,
    key,
    read_budget,
    snapshot_budget,
    catalog_pins,
    executor,
    *,
    terminal_enabled=False,
):
    @asynccontextmanager
    async def read(owner, target, *, snapshot=False, resource=None):
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target)
        # Only projections of already synchronized data may use this budget.
        # They do not dispatch RPCs, and retain all the same authority checks.
        budget = snapshot_budget if snapshot else read_budget
        if snapshot:
            budget.acquire(owner.user_id, target)
        else:
            await budget.acquire_read(connections, owner, target)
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
        except (ConnectionError, TimeoutError, RpcError) as exc:
            if isinstance(exc, RpcError) and exc.reason == "history_too_large":
                raise HTTPException(409, "单条历史内容超过读取上限，请在原终端查看。") from None
            raise TargetReadUnavailable(failure=exc, resource=resource) from None
        finally:
            budget.release(owner.user_id, target)

    in_flight = {}
    readers = {}

    async def shared_read(scope, operation, *args, **kwargs):
        # Readers have independent authorization, admission and deadlines. A
        # finished task must never serve a later request, even during cleanup.
        task = in_flight.get(scope)
        if task is None or task.done() or task.cancelling():
            task = asyncio.create_task(operation(*args, **kwargs))
            in_flight[scope] = task
        readers[task] = readers.get(task, 0) + 1
        try:
            return await asyncio.shield(task)
        finally:
            readers[task] -= 1
            if not readers[task]:
                del readers[task]
                if in_flight.get(scope) is task:
                    del in_flight[scope]
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def page(owner, target, cursor, search, archived, limit=30):
        async with read(owner, target) as entry:
            manager = entry.manager
            pins = ()
            if cursor is None and not archived and not search:
                # Verify each reader before sharing a projection with another device.
                try:
                    async with asyncio.timeout(3):
                        pins = await catalog_pins(owner, target, entry)
                except (RpcError, ConnectionError, TimeoutError):
                    pass
            scope = (
                "catalog",
                owner.workspace_id,
                owner.user_id,
                target,
                manager.epoch,
                manager.revision,
                cursor,
                search,
                archived,
                limit,
                pins,
            )
            return await shared_read(
                scope, project, entry, owner, target, cursor, search, archived, limit, pins
            )

    async def project(entry, owner, target, cursor, search, archived, limit, pins):
        m = entry.manager
        scoped = ScopedCursor(
            key, (owner.workspace_id, owner.user_id, target, m.epoch, "threads", search, archived, limit)
        )
        data = await m.saved_threads(scoped.unpack(cursor), search, archived=archived, catalog_limit=limit)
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
        # New activity on another client can push a cold pin off the first
        # native page. Supplement that page without advancing its cursor.
        missing = set(pins).difference(row["id"] for row in data["threads"])
        supplemented = set()
        if missing:
            params = m.saved_params()
            params.update(
                includedThreadIds=sorted(missing), limit=100, sortKey="recency_at", useStateDbOnly=True
            )
            try:
                async with asyncio.timeout(3):
                    rows, _ = catalog_page(await entry.rpc.call("thread/list", params))
            except (RpcError, ConnectionError, TimeoutError):
                # A failed supplemental read must not discard the primary page.
                rows = []
            for meta in rows:
                if meta["id"] in missing and m.eligible(meta) and not meta.get("ephemeral"):
                    missing.remove(meta["id"])
                    supplemented.add(meta["id"])
                    passive = dict(meta, status={"type": "notLoaded"}, canAcceptDirectInput=False)
                    data["threads"].append(ThreadState(meta["id"], passive).summary())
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
            ids, anchor = loaded_page(live, seen)
            loaded.update(eligible.intersection(ids))
            if anchor is None:
                break
        complete = not anchor or eligible.issubset(loaded)
        for row in data["threads"]:
            if row["id"] not in loaded:
                continue
            # The supplemental batch can include up to 100 active pins. Reuse
            # already verified live summaries instead of another RPC per pin.
            if (
                row["id"] in supplemented
                and m.synchronized
                and row["id"] in m.verified
                and (state := m.states.get(row["id"])) is not None
                and state.stale_until is None
                and state.metadata.get("status", {}).get("type") != "notLoaded"
                and m.eligible(state.metadata)
                and not state.metadata.get("ephemeral")
            ):
                row.update(state.summary())
                continue
            try:
                result = await entry.rpc.call("thread/read", {"threadId": row["id"], "includeTurns": False})
                meta = read_thread(result, row["id"])
            except (RpcError, InvalidNativeResponse):
                loaded.discard(row["id"])
                complete = False
                continue
            if not m.eligible(meta) or meta.get("ephemeral"):
                loaded.discard(row["id"])
                continue
            if meta["status"]["type"] != "notLoaded":
                snapshot = ThreadState(row["id"], meta).summary()
                for field in ("status", "flags", "needsAttention", "model", "modelProvider"):
                    row[field] = snapshot[field]
                # The saved index can still contain the first prompt or an
                # empty preview after the native rename has succeeded.
                if meta.get("name"):
                    row["title"] = snapshot["title"]
                attached = m.states.get(row["id"])
                if (
                    attached
                    and (attached.attached or attached.plan_release_until)
                    and row["id"] in m.verified
                    and attached.stale_until is None
                ):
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
                        "collaborationMode",
                        "modeRevision",
                        "goalRevision",
                        "proposalRevision",
                        "proposalPending",
                        "planRevision",
                        "planReportId",
                        "serviceTier",
                        "permissionProfile",
                        "actualModel",
                        "tokenUsage",
                        "contextRemainingPercent",
                        "initialCreatedAt",
                        "lastMessageAt",
                        "lastInputAt",
                        "lastMessage",
                        "lastAgentVersion",
                    ):
                        row[field] = live[field]
                    row["needsAttention"] = snapshot["needsAttention"] or live["needsAttention"]
                    if live["planReleasePending"]:
                        # The old subscription cannot see another client's new
                        # turn. Keep the fresh title, status and approval flags,
                        # but only a verified scan may resume monitoring.
                        row["planReleasePending"] = True
                        row["attachNote"] = live["attachNote"]
                        row["canSend"] = False
                        row["pendingUncertain"] |= snapshot["pendingUncertain"]
                        row["blockingAttention"] = snapshot["blockingAttention"] or live["blockingAttention"]
                        if snapshot["status"] != "idle" or snapshot["flags"]:
                            m.scan_wakeup.set()
            else:
                loaded.discard(row["id"])
        if terminal_enabled and not archived:
            await project_terminals(connections, entry, data["threads"], snapshot=False)
        return {
            **data,
            "targetId": target,
            "epoch": m.epoch,
            "nextCursor": scoped.pack(data["nextCursor"]),
            "loadedIds": sorted(loaded),
            "loadedComplete": complete,
        }

    @app.get("/api/v2/targets/{target_id}/threads", response_model=TargetPage)
    async def threads(
        target_id: str,
        request: Request,
        cursor: str | None = Query(None, max_length=4200),
        search: str = Query("", max_length=160),
        archived: bool = False,
        limit: int = Query(30, ge=1, le=100),
    ):
        return await read_while_connected(
            request, page(require(request), target_id, cursor, search.strip(), archived, limit)
        )

    @app.get("/api/v2/targets/{target_id}/active-threads", response_model=TargetPage)
    async def active_threads(target_id: str, request: Request):
        """The already-verified loaded projection; no historical scan or resume."""
        async with read(require(request), target_id, snapshot=True) as entry:
            manager = entry.manager
            rows = [
                summary
                for summary in manager.state()["threads"]
                if summary["id"] in manager.verified
                and (state := manager.states.get(summary["id"])) is not None
                and manager.eligible(state.metadata)
                and not state.metadata.get("ephemeral")
            ]
            if terminal_enabled:
                await project_terminals(connections, entry, rows, snapshot=True)
            return {
                "targetId": target_id,
                "epoch": manager.epoch,
                "threads": rows,
                "nextCursor": None,
                "loadedIds": sorted(row["id"] for row in rows),
                "loadedComplete": not manager.scan_health.stale,
            }

    @app.get("/api/v2/targets/{target_id}/pending", response_model=PendingIndex)
    async def pending_index(target_id: str, request: Request):
        """Read the synchronized activity index independently of catalog queries."""
        async with read(require(request), target_id, snapshot=True) as entry:
            manager = entry.manager
            snapshot = manager.state()
            items = []
            complete = (
                snapshot["connected"]
                and not manager.scan_health.stale
                and all(
                    state.attached or (state.id in manager.verified and state.idle_plan_release)
                    for state in manager.states.values()
                )
            )
            for state in manager.states.values():
                if state.stale_until is None or not manager.allowed(state.id):
                    continue
                if state.pending or state.async_pending or state.pending_uncertain or state.facts().flags:
                    # Short-lived hint only. No old title, request keys, body or
                    # apparent permission to answer while membership is unknown.
                    items.append(
                        {
                            "threadId": state.id,
                            "title": "会话待核验",
                            "pendingKeys": [],
                            "pendingCount": len(state.pending) + len(state.async_pending),
                            "pendingUncertain": True,
                            "attached": False,
                            "blockingAttention": True,
                        }
                    )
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
                if not state.attached or state.pending_uncertain or (summary["flags"] and not state.pending):
                    complete = False
            return {
                "targetId": target_id,
                "epoch": manager.epoch,
                # The workspace compares this with the native control sequence
                # from targets.changed. Freshness uses catalogRevision separately.
                "revision": manager.last_seq,
                "complete": complete,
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

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/message-time", response_model=TargetMessageTime)
    async def message_time(target_id: str, thread_id: str, request: Request, archived: bool = False):
        # Read only the latest message and user-input timestamps. The same owner,
        # native account/allowlist, read budget and connection epoch gates apply
        # as for transcript reads; no resume or history bodies leave this route.
        async with read(require(request), target_id) as entry:
            result = await read_while_connected(
                request, entry.manager.history.last_message_time(thread_id, archived=archived)
            )
            return {**result, "epoch": entry.manager.epoch, "targetId": target_id, "threadId": thread_id}

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/transcript", response_model=TargetTranscript)
    async def transcript(
        target_id: str,
        thread_id: str,
        request: Request,
        archived: bool = False,
        cursor: str | None = Query(None, max_length=4200),
    ):
        owner = require(request)
        async with read(owner, target_id, resource="历史消息") as entry:
            m = entry.manager
            scoped = ScopedCursor(
                key,
                (owner.workspace_id, owner.user_id, target_id, m.epoch, "transcript", thread_id, archived),
            )
            # Verify each caller's signed position before joining work. The
            # cursor context already binds owner, workspace, target, epoch,
            # thread, resource and archive mode. A newer projection reads anew.
            position = scoped.unpack(cursor)
            scope = ("transcript", scoped.context, m.revision, position)
            result = await read_while_connected(
                request,
                shared_read(scope, m.history.transcript, thread_id, position, archived=archived),
            )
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
            result = await read_while_connected(
                request,
                m.history.turn_activity(thread_id, turn_id, scoped.unpack(cursor), limit, archived=archived),
            )
            return {**result, "nextCursor": scoped.pack(result["nextCursor"])}

    @app.get(
        "/api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}",
        response_model=ItemContentResponse,
        response_model_exclude_unset=True,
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
        images: bool = Query(
            False, description="Read bounded image previews instead of text at offset zero."
        ),
    ):
        async with read(require(request), target_id, resource="图片预览" if images else "消息详情") as entry:
            return await read_while_connected(
                request,
                entry.manager.history.item_content(
                    thread_id, turnId, item_id, "images" if images else field, offset, archived=archived
                ),
            )

    @app.post(
        "/api/v2/targets/{target_id}/threads/{thread_id}/history-search", response_model=HistorySearchPage
    )
    async def history_search(target_id: str, thread_id: str, body: HistorySearchBody, request: Request):
        async with read(require(request), target_id) as entry:
            return await entry.search.page(
                thread_id, body.query, body.cursor, archived=body.archived, keywords=body.keywords
            )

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
        owner = require(request)
        async with read(owner, target_id) as entry:
            epoch = entry.manager.epoch

            def verify():
                if connections.reader(owner, target_id) is not entry or entry.manager.epoch != epoch:
                    raise StaleScope("连接已变化，请刷新。")

            return {"targetId": target_id, "epoch": epoch, **await entry.manager.scan(verify=verify)}

    @app.post("/api/v2/targets/{target_id}/directory-tree", response_model=DirectoryTreePage)
    async def directory_tree(target_id: str, body: DirectoryTreeBody, request: Request):
        owner = require(request)
        async with read(owner, target_id) as entry:
            if body.connectionEpoch != entry.manager.epoch:
                raise StaleScope("连接已变化，请重新选择工作目录。")
            return await DirectoryTree(key, owner, target_id, entry).browse(body)

    @app.post("/api/v2/targets/{target_id}/directories", response_model=DirectoryTreePage, status_code=201)
    async def create_directory(target_id: str, body: CreateDirectoryBody, request: Request):
        owner = require(request)
        async with read(owner, target_id) as entry:

            def check():
                if (
                    entry.manager.epoch != body.connectionEpoch
                    or connections.reader(owner, target_id) is not entry
                ):
                    raise StaleScope("连接已变化，请刷新目录核对。")

            check()
            result = await DirectoryTree(key, owner, target_id, entry).create(body, check)
            check()
            connections.registry.repo.audit(owner, "directory.create", "success", target_id)
            return result

    @app.get("/api/v2/targets/{target_id}/directories", response_model=DirectoryCandidates)
    async def directories(
        target_id: str, request: Request, cursor: str | None = Query(None, max_length=4200)
    ):
        owner = require(request)
        async with read(owner, target_id) as entry:
            m = entry.manager
            scoped = ScopedCursor(key, (owner.workspace_id, owner.user_id, target_id, m.epoch, "directories"))
            result = await m.saved_threads(scoped.unpack(cursor), "")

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

    @app.get("/api/v2/targets/{target_id}/models", response_model=ModelsResponse)
    async def creation_models(
        target_id: str, request: Request, epoch: str = Query(min_length=1, max_length=128)
    ):
        async with read(require(request), target_id) as entry:
            if entry.manager.epoch != epoch:
                raise StaleScope("连接已变化，请重新选择设备。")
            return await entry.usage.provider_models(None)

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

    @app.get(
        "/api/v2/targets/{target_id}/threads/{thread_id}/children/{child_id}/transcript",
        response_model=TargetTranscript,
    )
    async def child_transcript(
        target_id: str,
        thread_id: str,
        child_id: str,
        request: Request,
        epoch: str = Query(min_length=1, max_length=128),
        cursor: str | None = Query(None, max_length=4200),
    ):
        owner = require(request)
        async with read(owner, target_id, resource="子智能体历史消息") as entry:
            m = entry.manager
            if epoch != m.epoch:
                raise StaleScope("连接已变化，请重新打开「子智能体」。")
            scoped = ScopedCursor(
                key, (owner.workspace_id, owner.user_id, target_id, epoch, "child", thread_id, child_id)
            )
            page = await read_while_connected(
                request, Workspaces(m).child_transcript(thread_id, child_id, scoped.unpack(cursor))
            )
            return {
                **page,
                "targetId": target_id,
                "threadId": child_id,
                "epoch": epoch,
                "nextCursor": scoped.pack(page["nextCursor"]),
            }

    @app.get(
        "/api/v2/targets/{target_id}/threads/{thread_id}/collaboration", response_model=TargetCollaboration
    )
    async def collaboration(target_id: str, thread_id: str, request: Request, epoch: str):
        async with read(require(request), target_id) as entry:
            m = entry.manager
            if m.epoch != epoch:
                raise Conflict("连接已变化。")
            scope = await m.read_scope(thread_id)
            if not scope.live or not scope.state.attached:
                raise Conflict("请先接入会话。")
            capability = await entry.usage.collaboration(thread_id)
            m.validate_read(scope)
            return {"targetId": target_id, "threadId": thread_id, "epoch": epoch, **capability}

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/details", response_model=TargetDetails)
    async def details(
        target_id: str,
        thread_id: str,
        request: Request,
        archived: bool = False,
        section: Literal["children", "goal", "plan"] | None = None,
    ):
        owner = require(request)
        async with read(owner, target_id) as entry:
            m = entry.manager
            scope = await m.read_scope(thread_id, archived=archived)
            children, goal, adopted = None, None, None
            if scope.live and scope.state.attached:
                service = Workspaces(m)
                if section in (None, "children"):
                    try:
                        children = await service.children(thread_id)
                    except RpcError:
                        pass
                if section in (None, "goal"):
                    try:
                        native = await service.goal(thread_id, include_proposal=True)
                        goal = await present_goal(executor, owner, target_id, entry, scope, native)
                        adopted = goal.pop("adoptedProposal", None)
                    except (RpcError, GoalChanged):
                        # Unavailable is distinct from a verified empty goal.
                        # Keep the draft, and still validate the scope below.
                        pass
            m.validate_read(scope)
            requested = section in (None, "plan")
            state = scope.state
            history = None
            if requested and not (scope.live and state.attached and (state.task_plan or state.last_plan)):
                history = await connections.thread_store.plans.lookup(entry, thread_id)
                m.validate_read(scope)
            show_plan = requested and scope.live and state.attached
            # New native steps may have arrived while the disk read was in
            # flight. A stored checklist may only populate historical fields.
            last = state.last_plan if show_plan else None
            last_at = state.last_plan_confirmed_at if show_plan else None
            if history and not (show_plan and (state.task_plan or state.last_plan or state.plan_updates)):
                last, last_at = history
            return {
                "targetId": target_id,
                "threadId": thread_id,
                "epoch": m.epoch,
                "thread": scope.state.summary(),
                "children": children,
                "goal": goal,
                "plan": scope.state.task_plan if show_plan else None,
                "lastPlan": last,
                "planConfirmedAt": state.plan_confirmed_at if show_plan else None,
                "lastPlanConfirmedAt": last_at,
                "planIssue": state.plan_issue if show_plan else None,
                "proposal": scope.state.proposals.proposal if show_plan else None,
                "proposalPending": bool(show_plan and scope.state.proposals.pending),
                "adoptedProposal": scope.state.proposals.adopted
                if show_plan and section == "plan"
                else adopted,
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
        """An invalidated Web session takes precedence over a failed target read (401). A valid
        session may still receive a target rejection or temporary failure."""
        owner = require(request)
        try:
            async with read(owner, target_id) as entry:
                return await entry.usage.limits()
        except (HTTPException, StaleScope, PermissionError, KeyError):
            # Disabling a user can close the transport before read() reaches
            # its final authorization check. Check the same session without
            # charging a second request or changing the error for live users.
            with connections.registry.repo.db() as db:
                if not authorized_session(db, owner):
                    raise SessionRequired() from None
            raise
