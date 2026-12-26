"""Size-aware native item reads. Native cursors advance only across whole pages."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .domain import item_timing, json_bytes
from .rpc import AppServer, RpcError
from .session_scan import InvalidNativeResponse, page_data, valid_id

FIRST_TURN = {"limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"}
OLDER_TURNS = 2
HISTORY_BYTES = 2 * 1024 * 1024
FIRST_ITEMS = 4
MAX_ITEMS_PER_REQUEST = 16
DEFER_OUTPUT = {"commandExecution": True, "mcpToolCall": True}


@dataclass
class HistoryBudget:
    """A producer page is indivisible. One large page stops all further prefetch."""

    remaining: int = HISTORY_BYTES
    batch: int = FIRST_ITEMS

    def consume(self, page: dict) -> None:
        size = json_bytes(page)
        self.remaining -= size
        count = len(page["data"])
        if count:
            # Aim for small subsequent pages even when the remaining budget is large.
            target = max(0, min(256 * 1024, self.remaining))
            self.batch = max(1, min(MAX_ITEMS_PER_REQUEST, target * count // size))


async def item_page(rpc, params: dict, check: Callable[[], None]) -> dict:
    """Never retry a write or attach. A 1009 retires only the SSH history channel."""
    params = {**params, "deferImages": True}
    while True:
        check()
        try:
            result = await rpc.call(
                "thread/items/list", params, **({"before_send": check} if isinstance(rpc, AppServer) else {})
            )
        except RpcError as exc:
            if exc.reason != "history_too_large" or params["limit"] <= 1:
                raise
            params = {**params, "limit": params["limit"] // 2}
            continue
        check()
        rows, _ = page_data(result)
        if len(rows) > params["limit"] or any(
            not isinstance(row, dict) or not isinstance(row.get("item"), dict) for row in rows
        ):
            raise InvalidNativeResponse()
        return result


def turn_page(page: dict, *, seen: set[str] | None = None) -> tuple[list[dict], str | None]:
    turns, cursor = page_data(page, seen)
    if any(
        not isinstance(turn, dict)
        or not valid_id(turn.get("id"))
        or not isinstance(turn.get("items", []), list)
        or not all(isinstance(item, dict) for item in turn.get("items", []))
        for turn in turns
    ) or len({turn["id"] for turn in turns}) != len(turns):
        raise InvalidNativeResponse()
    return turns, cursor


async def warm_attachment(
    rpc, ident: str, page: dict, check: Callable[[], None], *, seconds: float
) -> tuple[list[dict], bool]:
    """Complete the newest turn first. Never hold a live subscription for slow history."""
    turns, cursor = turn_page(page)
    if not turns:
        return [], False
    budget = HistoryBudget()
    budget.remaining -= json_bytes(page)
    requests = 12  # Safety bound for empty/non-displayable pages, independent of turn size.
    # Keep accepting native inline items when provided. No full snapshot is requested.
    snapshot = [dict(turn, truncatedItems=not bool(turn.get("items"))) for turn in turns]

    async def fill(turn: dict):
        nonlocal requests
        if turn.get("items"):
            return
        items: list[dict[str, Any]] = []
        turn["items"] = items
        position = None
        seen: set[str] = set()
        item_ids = set()
        while requests and budget.remaining > 0:
            requests -= 1
            result = await item_page(
                rpc,
                {
                    "threadId": ident,
                    "turnId": turn["id"],
                    "sortDirection": "desc",
                    "limit": budget.batch,
                    "cursor": position,
                    "deferOutput": DEFER_OUTPUT,
                },
                check,
            )
            entries, position = page_data(result, seen)
            budget.consume(result)
            batch = []
            for entry in entries:
                raw = entry["item"]
                if entry.get("turnId") != turn["id"] or not valid_id(raw.get("id")):
                    raise InvalidNativeResponse()
                if raw["id"] not in item_ids:
                    item_ids.add(raw["id"])
                    batch.append(
                        {
                            **raw,
                            **item_timing(entry),
                            **({"outputDeferred": True} if entry.get("outputDeferred") else {}),
                        }
                    )
            items[:0] = reversed(batch)
            if not position:
                turn["truncatedItems"] = False
                return

    if seconds <= 0:
        return snapshot, True
    try:
        async with asyncio.timeout(seconds):
            for turn in snapshot:
                await fill(turn)
            if cursor and budget.remaining > 0 and requests:
                check()
                older = await rpc.call(
                    "thread/turns/list",
                    {**FIRST_TURN, "threadId": ident, "cursor": cursor, "limit": OLDER_TURNS},
                )
                check()
                previous, _ = turn_page(older, seen={cursor})
                if len(previous) > OLDER_TURNS or {t["id"] for t in previous} & {t["id"] for t in snapshot}:
                    raise InvalidNativeResponse()
                budget.remaining -= json_bytes(older)
                for turn in previous:
                    if budget.remaining <= 0 or not requests:
                        break
                    entry = dict(turn, truncatedItems=not bool(turn.get("items")))
                    snapshot.append(entry)
                    await fill(entry)
    except (RpcError, TimeoutError, ConnectionError):
        # The live client has already subscribed. Preserve approvals and buffered events.
        return snapshot, True
    return snapshot, any(t.get("truncatedItems") for t in snapshot)
