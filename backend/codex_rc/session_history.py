"""Read-only history projection for one authorized SessionManager connection.

The manager owns authorization, epoch verification and native transport. This
module owns pagination, timing projection and bounded item content reads.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from uuid import UUID

from .attachments import history_images
from .domain import (
    ACTIVITY_ITEM_TYPES,
    CHAT_ITEM_TYPES,
    HISTORY_PAGE_SIZE,
    MAX_TEXT,
    MAX_TURNS,
    SAVED_PAGE_SIZE,
    SAVED_SOURCES,
    TRANSCRIPT_PAGE_BYTES,
    TRANSCRIPT_PAGE_SIZE,
    Conflict,
    ThreadState,
    budget_item,
    failure_message,
    display_item,
    display_turn,
    has_activity,
    item_field,
    json_bytes,
    merge_item_timing,
    message_time,
)
from .rpc import RpcError
from .session_scan import catalog_page

if TYPE_CHECKING:
    from .sessions import ReadScope, SessionManager


def completed_duration(turn: dict) -> int | None:
    if turn.get("status") != "completed":
        return None
    end, start, duration = turn.get("completedAt"), turn.get("startedAt"), turn.get("durationMs")
    if type(end) is not int or end <= 0:
        return None
    if type(duration) is int and duration >= 0:
        return duration
    if type(start) is int and 0 < start <= end:
        return (end - start) * 1000
    return None


class SessionHistory:
    def __init__(self, manager: SessionManager):
        self.manager = manager

    async def turns_page(self, ident: str, cursor: str | None) -> dict:
        """Read-only pagination of one authorized live or stored thread."""
        scope = await self.manager.read_scope(ident)
        rpc = self.manager.ensure_connected()

        async def page(anchor: str | None, limit: int) -> dict:
            try:
                return await rpc.call(
                    "thread/turns/list",
                    {
                        "threadId": ident,
                        "cursor": anchor,
                        "limit": limit,
                        "itemsView": "full",
                        "sortDirection": "desc",
                    },
                )
            except RpcError as exc:
                if anchor is not None or not self.manager.confirm_unmaterialized(scope, exc):
                    raise
                return {"data": [], "nextCursor": None}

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
        self.manager.validate_read(scope)
        normalized = {turn["id"]: display_turn(turn) for turn in reversed(entries)}
        return {"turns": list(normalized.values()), "nextCursor": next_cursor}

    async def earlier_items(self, ident: str, turn_id: str, anchor: str | None, cursor: str | None):
        scope = await self.manager.read_scope(ident)
        rpc = self.manager.ensure_connected()
        params = {"threadId": ident, "turnId": turn_id, "sortDirection": "desc", "limit": 50}
        if cursor:
            params["cursor"] = cursor
        elif anchor:
            params["cursor"] = {"type": "item", "itemId": anchor}
        result = await rpc.call("thread/items/list", params)
        self.manager.validate_read(scope)
        items = []
        for entry in reversed(result.get("data", [])):
            if entry.get("turnId") != turn_id:
                continue
            item = display_item(entry.get("item") or {}, entry)
            if item:
                if entry.get("outputDeferred"):
                    item["truncatedOutput"] = True
                items.append(budget_item(item, 50))
        return {"items": items, "nextCursor": result.get("nextCursor")}

    async def last_message_time(self, ident: str, *, archived: bool = False) -> dict:
        """Bounded timestamp-only history lookup; never attach or resume a thread."""
        scope = await self.manager.read_scope(ident, archived=archived)
        if scope.live:
            live = scope.state.summary()
            if live["lastMessageAt"] is not None:
                return {"lastMessageAt": live["lastMessageAt"], "lastInputAt": live["lastInputAt"]}
        # Presence and timestamp are distinct. A newer untimed message must
        # never inherit an earlier message's time. Share one bounded scan for
        # both keys, including conversations where a reply follows the input.
        times = {}
        indexed = (scope.state.metadata.get("recencyAt") or 0) > 0
        cursor = None
        seen = set()
        for _ in range(3):
            params = {"threadId": ident, "sortDirection": "desc", "limit": 20}
            if cursor:
                params["cursor"] = cursor
            result = await self.manager.read_item_page(scope, params)
            self.manager.validate_read(scope)
            for entry in result.get("data", []):
                item = entry.get("item") or {}
                kind = item.get("type")
                if "lastInputAt" not in times and kind == "userMessage":
                    times["lastInputAt"] = message_time(item, entry)
                if "lastMessageAt" not in times and kind in CHAT_ITEM_TYPES and item_field(item, "text"):
                    times["lastMessageAt"] = message_time(item, entry)
                if len(times) == 2:
                    return times
            # The native recency index already provides a catalog ordering
            # key. Don't read extra pages just to refine that key.
            if indexed and "lastMessageAt" in times:
                break
            cursor = result.get("nextCursor")
            if not cursor or cursor in seen:
                break
            seen.add(cursor)
        return {"lastMessageAt": times.get("lastMessageAt"), "lastInputAt": times.get("lastInputAt")}

    async def read_turn_timings(self, scope: ReadScope, turn_ids: set[str]) -> dict[str, dict]:
        """Fetch only native turn metadata for visible messages, without loading activity."""
        rpc = self.manager.ensure_connected()
        found = {}
        cursor = None
        seen = set()
        # Metadata-only requests are bounded even for very old histories. Never
        # manufacture a completion time from an item or the browser clock.
        for _ in range(3):
            try:
                page = await rpc.call(
                    "thread/turns/list",
                    {
                        "threadId": scope.state.id,
                        "cursor": cursor,
                        "limit": 100,
                        "itemsView": "notLoaded",
                        "sortDirection": "desc",
                    },
                    timeout=3,
                )
            except (RpcError, TimeoutError):
                self.manager.validate_read(scope)
                break
            self.manager.validate_read(scope)
            for turn in page.get("data", [])[:100]:
                if turn.get("id") in turn_ids:
                    found[turn["id"]] = {
                        key: turn.get(key) for key in ("status", "startedAt", "completedAt", "durationMs")
                    }
                    if message := failure_message(turn):
                        found[turn["id"]]["failureMessage"] = message
            cursor = page.get("nextCursor")
            if turn_ids <= found.keys() or not cursor or cursor in seen:
                break
            seen.add(cursor)
        return found

    async def transcript(
        self,
        ident: str,
        cursor: str | None,
        limit: int = TRANSCRIPT_PAGE_SIZE,
        view: str = "all",
        turn_id: str | None = None,
        *,
        archived: bool = False,
    ) -> dict:
        """A bounded visible-item page across turns, using the official opaque item cursor."""
        scope = await self.manager.read_scope(ident, archived=archived)
        state = scope.state
        entries = []
        seen_items = set()
        seen_cursors = {cursor} if cursor else set()
        activity_turns = set()
        next_cursor = cursor
        # Upstream also includes items that this UI does not render (e.g. reasoning).
        # Request only the remaining slots per call, so no visible item is lost at a page boundary.
        # Bound calls for histories dominated by unsupported item types.
        for _ in range(24 if view == "messages" else 12):
            result = await self.manager.read_item_page(
                scope,
                {
                    "threadId": ident,
                    "cursor": next_cursor,
                    "limit": limit - len(entries),
                    "sortDirection": "desc",
                    **(
                        {"deferOutput": {"commandExecution": True, "mcpToolCall": True}}
                        if view == "messages" and turn_id
                        else {}
                    ),
                    **({"turnId": turn_id} if turn_id else {}),
                },
            )
            self.manager.validate_read(scope)
            raw = result.get("data", [])
            if len(raw) > limit - len(entries):
                raise Conflict("后台返回的历史分页大小异常。")
            for entry in raw:
                entry_turn = entry.get("turnId")
                if not entry_turn or (turn_id and entry_turn != turn_id):
                    continue
                raw_item = entry.get("item") or {}
                typ = raw_item.get("type")
                if typ in ACTIVITY_ITEM_TYPES:
                    activity_turns.add(entry_turn)
                if view == "messages" and typ not in CHAT_ITEM_TYPES:
                    continue
                if view == "activity" and typ not in ACTIVITY_ITEM_TYPES:
                    continue
                item = display_item(raw_item, entry)
                if (
                    item is None
                    or (view == "messages" and not item.get("text"))
                    or (entry_turn, item["id"]) in seen_items
                ):
                    continue
                seen_items.add((entry_turn, item["id"]))
                if entry.get("outputDeferred"):
                    item["truncatedOutput"] = True
                entries.append((entry_turn, item))
            next_cursor = result.get("nextCursor")
            if next_cursor in seen_cursors:
                raise Conflict("历史记录分页游标未推进，请重新打开会话。")
            if len(entries) >= limit or not next_cursor:
                break
            seen_cursors.add(next_cursor)
        timings = {}
        if view == "messages" and turn_id is None:
            missing = {
                ident
                for ident, _ in entries
                if ident != state.active_turn and completed_duration(state.turns.get(ident, {})) is None
            }
            if missing:
                timings = await self.read_turn_timings(scope, missing)
        self.manager.validate_read(scope)
        turns = {}
        for entry_turn, item in reversed(entries):
            cached = state.turns.get(entry_turn, {})
            native = (
                cached
                if completed_duration(cached) is not None or entry_turn == state.active_turn
                else timings.get(entry_turn, cached)
            )
            turn = turns.setdefault(
                entry_turn,
                {
                    "id": entry_turn,
                    "status": native.get("status") or "unknown",
                    "failureMessage": native.get("failureMessage") or cached.get("failureMessage"),
                    "startedAt": native.get("startedAt"),
                    "completedAt": native.get("completedAt"),
                    "durationMs": completed_duration(native),
                    "actualModel": cached.get("actualModel"),
                    "items": [],
                    **(
                        {
                            "hasActivity": entry_turn in activity_turns or not cached or has_activity(cached),
                            "cachedActivityCount": sum(
                                i["type"] in ACTIVITY_ITEM_TYPES for i in cached.get("items", [])
                            )
                            if cached
                            else None,
                        }
                        if view == "messages"
                        else {}
                    ),
                },
            )
            # Live items may contain more recent streaming content than the stored history.
            latest = next((i for i in cached.get("items", []) if i["id"] == item["id"]), None)
            turn["items"].append(budget_item(merge_item_timing(item, latest) if latest else item, limit))
        if view == "messages" and cursor is None and state.turns:
            last = state.turns[next(reversed(state.turns))]
            if last.get("failureMessage") and last["id"] not in turns:
                turns[last["id"]] = {
                    "id": last["id"],
                    "status": "failed",
                    "failureMessage": last["failureMessage"],
                    "items": [],
                    "hasActivity": has_activity(last),
                }
        page = {"turns": list(turns.values()), "nextCursor": next_cursor}
        if json_bytes(page) > TRANSCRIPT_PAGE_BYTES:
            raise Conflict("历史记录超出响应预算，请降低页大小。")
        return page

    async def turn_activity(
        self, ident: str, turn_id: str, cursor: str | None, limit: int, *, archived=False
    ) -> dict:
        page = await self.transcript(ident, cursor, limit, "activity", turn_id, archived=archived)
        return {
            "items": [item for turn in page["turns"] for item in turn["items"]],
            "nextCursor": page["nextCursor"],
        }

    async def item_content(
        self, ident: str, turn_id: str, item_id: str, field: str, offset: int, *, archived=False
    ):
        scope = await self.manager.read_scope(ident, archived=archived)
        rpc = self.manager.ensure_connected()
        result = await rpc.call(
            "thread/items/read", {"threadId": ident, "turnId": turn_id, "itemIds": [item_id]}
        )
        self.manager.validate_read(scope)
        for entry in result.get("data", []):
            item = entry.get("item") or {}
            if entry.get("turnId") == turn_id and item.get("id") == item_id:
                if field == "images":
                    if offset or item.get("type") != "userMessage":
                        raise KeyError(item_id)
                    images = await asyncio.to_thread(history_images, item)
                    self.manager.validate_read(scope)
                    return {"images": images, "text": "", "nextOffset": None, "totalLength": 0}
                text = item_field(item, field)
                if text is None:
                    raise KeyError(item_id)
                end = min(len(text), offset + MAX_TEXT)
                return {
                    "text": text[offset:end],
                    "nextOffset": end if end < len(text) else None,
                    "totalLength": len(text),
                }
        raise KeyError(item_id)

    def saved_params(self, cursor: str | None = None, search: str = "", ident: str | None = None) -> dict:
        """Restrict persisted history at the server, not just in the browser."""
        params = {
            "cursor": cursor,
            "limit": SAVED_PAGE_SIZE,
            "archived": False,
            "currentAccountOnly": True,
            "sortKey": "updated_at",
            "sortDirection": "desc",
            "sourceKinds": SAVED_SOURCES,
            "modelProviders": [],
        }
        if ident is not None:
            params["includedThreadIds"] = [ident]
        elif self.manager.allowlist and len(self.manager.allowlist) <= 100:
            params["includedThreadIds"] = sorted(self.manager.allowlist)
        if search:
            params["searchTerm"] = search
        return params

    async def saved_threads(
        self,
        cursor: str | None,
        search: str,
        archived: bool = False,
        *,
        catalog: bool = False,
        catalog_limit: int = 100,
    ) -> dict:
        rpc = self.manager.ensure_connected()
        search = search.strip()
        exact_id = None
        try:
            if search and str(UUID(search)) == search.lower():
                exact_id = search.lower()
        except ValueError:
            pass
        if exact_id and not self.manager.allowed(exact_id):
            return {"threads": [], "nextCursor": None}
        params = self.manager.saved_params(cursor, "" if exact_id else search, exact_id)
        params["archived"] = archived
        if catalog:
            # Match the native Agents overview's indexed metadata, without
            # replaying rollouts or attaching every persisted thread.
            params.update(sortKey="recency_at", useStateDbOnly=True, limit=catalog_limit)
        epoch = self.manager.epoch
        result = await rpc.call("thread/list", params)
        if epoch != self.manager.epoch or self.manager.ensure_connected() is not rpc:
            raise Conflict("账户或连接已变化。")
        threads = []
        rows, next_cursor = catalog_page(result, {cursor} if cursor else set())
        for meta in rows:
            if (
                self.manager.eligible(meta)
                and (exact_id is None or meta["id"] == exact_id)
                and not meta.get("ephemeral")
                and (catalog or archived or meta.get("status", {}).get("type") == "notLoaded")
                and (catalog or meta["id"] not in self.manager.states)
            ):
                if catalog:
                    # The live stream, not the catalog, authorizes live actions.
                    # Cold metadata is deliberately passive even during scan races.
                    readonly = dict(meta, status={"type": "notLoaded"}, canAcceptDirectInput=False)
                    threads.append(ThreadState(meta["id"], readonly).summary())
                else:
                    threads.append(ThreadState(meta["id"], meta).summary())
        return {"threads": threads, "nextCursor": next_cursor}
