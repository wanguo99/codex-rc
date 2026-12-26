"""Read-only history projection for one authorized SessionManager connection.

The manager owns authorization, epoch verification and native transport. This
module owns pagination, timing projection and bounded item content reads.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING
from uuid import UUID

from .attachments import history_images
from .domain import (
    ACTIVITY_ITEM_TYPES,
    CHAT_ITEM_TYPES,
    TRANSCRIPT_ITEM_TYPES,
    MAX_TEXT,
    SAVED_PAGE_SIZE,
    SAVED_SOURCES,
    TRANSCRIPT_PAGE_BYTES,
    TRANSCRIPT_PAGE_SIZE,
    Conflict,
    ThreadState,
    budget_item,
    transcript_item,
    failure_message,
    display_item,
    has_activity,
    item_field,
    json_bytes,
    merge_item_timing,
    message_time,
)
from .rpc import AppServer, RpcError
from .session_scan import catalog_page, valid_id
from .history_loading import DEFER_OUTPUT, FIRST_TURN, OLDER_TURNS, HistoryBudget, turn_page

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
        budget = HistoryBudget()
        for _ in range(3):
            params = {"threadId": ident, "sortDirection": "desc", "limit": budget.batch}
            if cursor:
                params["cursor"] = cursor
            result = await self.manager.read_item_page(scope, params)
            self.manager.validate_read(scope)
            budget.consume(result)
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
            if budget.remaining <= 0 or not cursor or cursor in seen:
                break
            seen.add(cursor)
        return {"lastMessageAt": times.get("lastMessageAt"), "lastInputAt": times.get("lastInputAt")}

    @staticmethod
    def _position(cursor):
        # Only the signed, scope-checked inner position reaches this code.
        # Keep the turn cursor and an optional unfinished item stream separate.
        if not cursor:
            return None, None, None
        try:
            position = json.loads(cursor)
            if not isinstance(position, list) or len(position) != 3:
                raise ValueError
            older, turn_id, items = position
            if older is not None and (not isinstance(older, str) or not older):
                raise ValueError
            if items is not None:
                if not valid_id(turn_id) or not isinstance(items, str) or not items:
                    raise ValueError
            elif turn_id is not None or older is None:
                raise ValueError
            return older, turn_id, items
        except (TypeError, ValueError, RecursionError):
            raise Conflict("历史分页位置已失效，请重新打开会话。") from None

    async def _next_turn(self, scope: ReadScope, cursor: str | None):
        rpc = self.manager.ensure_connected()
        self.manager.validate_read(scope)
        try:
            page = await rpc.call(
                "thread/turns/list", {**FIRST_TURN, "threadId": scope.state.id, "cursor": cursor}
            )
        except RpcError as exc:
            if cursor is None and self.manager.confirm_unmaterialized(scope, exc):
                return None, None
            raise
        self.manager.validate_read(scope)
        turns, older = turn_page(page)
        if len(turns) > 1 or (older and (older == cursor or not turns)):
            raise Conflict("历史轮次分页异常，请重新打开会话。")
        return (turns[0] if turns else None), older

    async def transcript(
        self,
        ident: str,
        cursor: str | None,
        limit: int = TRANSCRIPT_PAGE_SIZE,
        *,
        turn_id: str | None = None,
        archived: bool = False,
    ) -> dict:
        """Read the newest turn first, then at most two preceding turns in order."""
        scope = await self.manager.read_scope(ident, archived=archived)
        return await self.read_transcript(scope, cursor, limit, turn_id=turn_id)

    async def read_transcript(
        self,
        scope: ReadScope,
        cursor: str | None,
        limit: int = TRANSCRIPT_PAGE_SIZE,
        *,
        turn_id: str | None = None,
    ) -> dict:
        """Requires an already authorized main or descendant read scope."""
        state = scope.state
        ident = state.id
        messages = turn_id is None
        entries = []
        seen_items = set()
        activity_turns = set()
        proposal = None
        timings = {}
        budget = HistoryBudget()
        older, current, position = self._position(cursor) if messages else (None, turn_id, cursor)
        # Bound sparse/hidden native items even if they carry almost no bytes.
        calls = 24 if messages else 12
        for _ in range(OLDER_TURNS if messages and cursor and not current else 1):
            if messages:
                # The signed position for a partial turn points to the start of
                # its metadata page. Do not put failure text in URLs. Recheck
                # the ID before reusing a native item cursor, including when a
                # new turn appeared at the head since the previous request.
                for _ in range(1 + OLDER_TURNS):
                    start = older
                    turn, older = await self._next_turn(scope, start)
                    if not current or (turn and turn["id"] == current) or not older:
                        break
                if current and (not turn or turn["id"] != current):
                    raise Conflict("历史轮次已变化，请重新打开会话。")
                if not turn:
                    break
                current = turn["id"]
                if current in timings:
                    raise Conflict("历史记录分页游标未推进，请重新打开会话。")
                timings[current] = {
                    key: turn.get(key) for key in ("status", "startedAt", "completedAt", "durationMs")
                }
                if message := failure_message(turn):
                    timings[current]["failureMessage"] = message
                budget.remaining -= json_bytes(turn)
            seen_cursors = {position} if position else set()
            # Do not split a native page, including one which crosses the byte target.
            # Resume a partially read turn before requesting an older turn.
            while True:
                calls -= 1
                result = await self.manager.read_item_page(
                    scope,
                    {
                        "threadId": ident,
                        "cursor": position,
                        "limit": min(budget.batch, limit - len(entries)),
                        "sortDirection": "desc",
                        "turnId": current,
                        **({"deferOutput": DEFER_OUTPUT} if messages else {}),
                    },
                )
                self.manager.validate_read(scope)
                budget.consume(result)
                for entry in result["data"]:
                    if entry.get("turnId") != current:
                        raise Conflict("历史记录所属轮次不匹配，请重新打开会话。")
                    raw_item = entry["item"]
                    typ = raw_item.get("type")
                    if (
                        typ == "plan"
                        and proposal is None
                        and messages
                        and scope.live
                        and state.attached
                        and state.proposals.proposal is None
                        and timings[current]["status"] == "completed"
                    ):
                        # Entries are newest first. Keep this candidate private
                        # until the whole authorized page has been validated.
                        proposal = (current, raw_item)
                    if typ in ACTIVITY_ITEM_TYPES:
                        activity_turns.add(current)
                    if typ not in (TRANSCRIPT_ITEM_TYPES if messages else ACTIVITY_ITEM_TYPES):
                        continue
                    item = display_item(raw_item, entry)
                    if (
                        item is None
                        or (messages and not item.get("text"))
                        or (current, item["id"]) in seen_items
                    ):
                        continue
                    seen_items.add((current, item["id"]))
                    if entry.get("outputDeferred"):
                        item["truncatedOutput"] = True
                    entries.append((current, item))
                position = result.get("nextCursor")
                if position in seen_cursors:
                    raise Conflict("历史记录分页游标未推进，请重新打开会话。")
                if not position:
                    current = None
                    break
                if len(entries) >= limit or budget.remaining <= 0 or not calls:
                    break
                seen_cursors.add(position)
            if current or not older or len(entries) >= limit or budget.remaining <= 0 or not calls:
                break
        next_cursor = position
        if messages and (position or older):
            next_cursor = json.dumps([start if position else older, current, position], separators=(",", ":"))
            if next_cursor == cursor:
                raise Conflict("历史记录分页游标未推进，请重新打开会话。")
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
                        if messages
                        else {}
                    ),
                },
            )
            # Live items may contain more recent streaming content than the stored history.
            latest = next((i for i in cached.get("items", []) if i["id"] == item["id"]), None)
            if latest:
                if latest.get("truncatedOutput") and not latest.get("output") and item.get("output"):
                    # A deferred live command has no output to supersede the explicit activity read.
                    item = merge_item_timing(latest, item)
                else:
                    item = merge_item_timing(item, latest)
            turn["items"].append(budget_item(transcript_item(item), limit))
        if messages and cursor is None and state.turns:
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
        if messages and cursor is None and older and not position and budget.remaining > 0 and calls:
            page["prefetchOlder"] = True
        if json_bytes(page) > TRANSCRIPT_PAGE_BYTES:
            raise Conflict("历史记录超出响应预算，请降低页大小。")
        if (
            messages
            and scope.live
            and state.attached
            and state.proposals.history_page(cursor, next_cursor, proposal)
        ):
            self.manager.changed()
        return page

    async def turn_activity(
        self, ident: str, turn_id: str, cursor: str | None, limit: int, *, archived=False
    ) -> dict:
        page = await self.transcript(ident, cursor, limit, turn_id=turn_id, archived=archived)
        return {
            "items": [item for turn in page["turns"] for item in turn["items"]],
            "nextCursor": page["nextCursor"],
        }

    async def _stored_item(self, scope: ReadScope, turn_id: str, item_id: str, *, preview: bool):
        rpc = self.manager.ensure_connected()
        params = {"threadId": scope.state.id, "turnId": turn_id, "itemIds": [item_id]}
        guard = (
            {"before_send": lambda: self.manager.validate_read(scope)} if isinstance(rpc, AppServer) else {}
        )
        # A live userMessage can precede its persisted row. Retry only an
        # empty page for that exact live image, never errors or mismatched IDs.
        for delay in (0, 0.15, 0.4):
            if delay:
                await asyncio.sleep(delay)
                self.manager.validate_read(scope)
                if self.manager.ensure_connected() is not rpc:
                    raise Conflict("账户或连接已变化。")
            result = await rpc.call("thread/items/read", params, **guard)
            self.manager.validate_read(scope)
            for entry in result.get("data", []):
                item = entry.get("item") or {}
                if entry.get("turnId") == turn_id and item.get("id") == item_id:
                    return item
            if result.get("data") != [] or not preview or not scope.live:
                break
            turn = scope.state.turns.get(turn_id, {})
            if not any(
                item.get("id") == item_id and item.get("type") == "userMessage" and item.get("imageLines")
                for item in turn.get("items", [])
            ):
                break
        raise KeyError(item_id)

    async def item_content(
        self, ident: str, turn_id: str, item_id: str, field: str, offset: int, *, archived=False
    ):
        scope = await self.manager.read_scope(ident, archived=archived)
        if field == "images" and offset:
            raise KeyError(item_id)
        item = await self._stored_item(scope, turn_id, item_id, preview=field == "images")
        if field == "images":
            if item.get("type") != "userMessage":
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
        params.update(archived=archived, sortKey="recency_at", useStateDbOnly=True, limit=catalog_limit)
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
            ):
                # Only the verified live stream authorizes live actions.
                readonly = dict(meta, status={"type": "notLoaded"}, canAcceptDirectInput=False)
                threads.append(ThreadState(meta["id"], readonly).summary())
        return {"threads": threads, "nextCursor": next_cursor}
