"""Bounded, explicitly paged search of one authorized live or stored thread; no index."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import unicodedata

from .domain import TRANSCRIPT_ITEM_TYPES, Conflict, item_field, item_timing
from .history_loading import HistoryBudget


class HistorySearch:
    def __init__(self, manager):
        self.manager = manager
        self.key = secrets.token_bytes(32)

    def encode(self, ident, epoch, query_digest, cursor, pages):
        body = json.dumps(
            [ident, epoch, query_digest, cursor, pages, int(time.time()) + 900], separators=(",", ":")
        ).encode()
        signature = hmac.digest(self.key, body, "sha256")
        return base64.urlsafe_b64encode(signature + body).decode()

    def decode(self, token, ident, epoch, query_digest):
        try:
            raw = base64.b64decode(token, altchars=b"-_", validate=True)
            signature, body = raw[:32], raw[32:]
            if not hmac.compare_digest(signature, hmac.digest(self.key, body, "sha256")):
                raise ValueError
            scope, generation, digest, cursor, pages, expires = json.loads(body)
            if (scope, generation, digest) != (ident, epoch, query_digest) or expires < time.time():
                raise ValueError
            if not isinstance(cursor, str) or not cursor or type(pages) is not int or not 1 <= pages < 100:
                raise ValueError
            return cursor, pages
        except (ValueError, TypeError, UnicodeError) as exc:
            raise Conflict("搜索游标过期或不属于当前查询，请重新搜索。") from exc

    async def page(self, ident: str, query: str, cursor: str | None, *, archived=False, keywords=False):
        m = self.manager
        scope = await m.read_scope(ident, archived=archived)
        epoch = scope.epoch
        needle = unicodedata.normalize("NFC", query.strip())
        if not needle or len(needle) > 300:
            raise Conflict("请输入 1–300 字的搜索词。")
        mode = "keywords:" if keywords else ""
        digest = hashlib.sha256((mode + str(archived) + "\0" + needle).encode()).hexdigest()
        upstream, pages = self.decode(cursor, ident, epoch, digest) if cursor else (None, 0)
        # Up to 20 native items per explicit search, in small adaptive batches.
        entries = []
        next_cursor = upstream
        seen_cursors = {upstream} if upstream else set()
        budget = HistoryBudget()
        try:
            async with asyncio.timeout(8):
                for _ in range(2):
                    limit = min(budget.batch, 20 - len(entries))
                    result = await m.read_item_page(
                        scope,
                        {"threadId": ident, "cursor": next_cursor, "limit": limit, "sortDirection": "desc"},
                    )
                    m.validate_read(scope)
                    budget.consume(result)
                    entries.extend(result["data"])
                    next_cursor = result.get("nextCursor")
                    if next_cursor in seen_cursors:
                        raise Conflict("历史搜索游标未推进。")
                    if not next_cursor or budget.remaining <= 0 or len(result["data"]) < limit:
                        break
                    seen_cursors.add(next_cursor)
        except TimeoutError as exc:
            raise Conflict("历史搜索超时，请稍后继续。") from exc
        found, seen = [], set()
        partial = 0
        terms = sorted(set(needle.split()), key=len, reverse=True) if keywords else [needle]
        pattern = re.compile(re.escape(terms[0]), re.IGNORECASE)
        remaining = [term.casefold() for term in terms[1:]]
        for entry in entries:
            item = entry.get("item") or {}
            turn_id, item_id = entry.get("turnId"), item.get("id")
            if (
                not turn_id
                or not item_id
                or item.get("type") not in TRANSCRIPT_ITEM_TYPES
                or (turn_id, item_id) in seen
            ):
                continue
            seen.add((turn_id, item_id))
            text = item_field(item, "text") or ""
            # Bounded per item; explicitly report when full raw text exceeds search budget.
            if len(text) > 100_000:
                partial += 1
                text = text[:100_000]
            text = unicodedata.normalize("NFC", text)
            hit = pattern.search(text)
            if hit and remaining:
                folded = text.casefold()
                if not all(term in folded for term in remaining):
                    continue
            if hit:
                excerpt = text[max(0, hit.start() - 100) : min(len(text), hit.end() + 100)]
                found.append(
                    {
                        "turnId": turn_id,
                        "itemId": item_id,
                        "role": "user" if item["type"] == "userMessage" else "agent",
                        "excerpt": excerpt,
                    }
                    | item_timing(item, entry)
                )
        at_limit = bool(next_cursor and pages + 1 >= 100)
        return {
            "matches": found,
            "scanned": len(entries),
            "partialCount": partial,
            "nextCursor": self.encode(ident, epoch, digest, next_cursor, pages + 1)
            if next_cursor and not at_limit
            else None,
            "limitReached": at_limit,
        }
