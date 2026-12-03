"""Manage the native Codex queue; RC never runs an independent task scheduler."""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Callable

from .sessions import SessionManager, Conflict, UncertainOperation
from .rpc import RpcError


class NativeQueue:
    def __init__(self, manager: SessionManager):
        self.manager = manager
        self.snapshot_key = secrets.token_bytes(16)

    async def list(self, ident: str):
        m = self.manager
        state = m.require(ident)
        rpc = m.ensure_connected()
        epoch = m.epoch
        params = {"threadId": ident, "limit": 100}
        items = []
        cursors = set()
        digest = hashlib.blake2s(key=self.snapshot_key, digest_size=16)
        digest.update(json.dumps([epoch, ident]).encode())
        seen_ids = set()
        for _ in range(5):
            try:
                page = await rpc.call("thread/queue/list", params)
            except RpcError:
                return {"available": False, "items": []}
            raw = page.get("data", [])
            if len(raw) > 100:
                raise Conflict("原生队列分页异常。")
            for item in raw:
                inputs = item.get("input") or []
                if not item.get("id") or item["id"] in seen_ids:
                    raise Conflict("原生队列项目身份异常。")
                seen_ids.add(item["id"])
                digest.update(
                    json.dumps([item["id"], inputs], sort_keys=True, separators=(",", ":")).encode()
                )
                editable = bool(inputs) and all(x.get("type") == "text" for x in inputs)
                full = "\n".join(x.get("text", "") if x.get("type") == "text" else "[附件]" for x in inputs)
                items.append(
                    {
                        "id": item["id"],
                        "text": full[:16000],
                        "editable": editable and len(full) <= 16000,
                        "truncated": len(full) > 16000,
                    }
                )
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if cursor in cursors or len(items) >= 500:
                raise Conflict("原生队列分页异常。")
            cursors.add(cursor)
            params["cursor"] = cursor
        else:
            raise Conflict("原生队列超过分页预算。")
        if epoch != m.epoch or m.states.get(ident) is not state:
            raise Conflict("会话已变化。")
        return {"available": True, "items": items, "snapshot": digest.hexdigest()}

    async def change(
        self,
        ident: str,
        action: str,
        operation_id: str,
        *,
        text=None,
        item_id=None,
        order=None,
        expected_snapshot=None,
        before_send: Callable[[], None] | None = None,
    ):
        m = self.manager
        s = m.require(ident)
        async with s.lock:
            rpc = m.ensure_connected()
            epoch = m.epoch
            if not s.attached or s.pending_uncertain:
                raise Conflict("会话正在同步。")
            revision = s.queue_revision
            queue = await self.list(ident)
            if not queue["available"]:
                raise Conflict("当前后台不支持原生队列。")
            if expected_snapshot is not None and expected_snapshot != queue["snapshot"]:
                raise Conflict("原生队列已被其他客户端修改，请刷新后重新确认。")
            items = {item["id"]: item for item in queue["items"]}
            params = {"threadId": ident}
            if action in {"add", "update"}:
                if not text or not text.strip():
                    raise Conflict("请输入消息。")
                params["input"] = [{"type": "text", "text": text}]
            if action == "add":
                params["clientUserMessageId"] = operation_id
            if action in {"update", "delete", "start"}:
                if item_id not in items:
                    raise Conflict("队列项已变化，请刷新。")
                params["queuedSubmissionId"] = item_id
                if action == "update" and not items[item_id]["editable"]:
                    raise Conflict("含附件或截断内容的队列项请在原终端编辑。")
            if action == "reorder":
                if len(order) != len(items) or set(order) != set(items):
                    raise Conflict("队列已变化，请刷新后重新排序。")
                params["queuedSubmissionIds"] = order
            if action == "start":
                meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get(
                    "thread", {}
                )
                if (
                    meta.get("id") != ident
                    or (meta.get("status") or {}).get("type") != "idle"
                    or s.pending
                    or s.pending_uncertain
                    or (meta.get("status") or {}).get("activeFlags")
                ):
                    raise Conflict("只能显式开始空闲且无待交互的会话队列。")

            def claim():
                if (
                    epoch != m.epoch
                    or m.rpc is not rpc
                    or m.states.get(ident) is not s
                    or not s.attached
                    or s.pending_uncertain
                    or s.queue_revision != revision
                ):
                    raise Conflict("会话或原生队列已变化，请刷新后确认。")
                if action == "start" and (
                    s.pending
                    or s.active_turn
                    or s.metadata.get("status", {}).get("activeFlags")
                    or s.metadata.get("status", {}).get("type") != "idle"
                ):
                    raise Conflict("只能显式开始空闲且无待交互的会话队列。")
                if before_send:
                    before_send()

            if before_send is None:
                claim()
            await rpc.call(
                "thread/queue/" + action, params, **({"before_send": claim} if before_send else {})
            )
            if epoch != m.epoch:
                raise UncertainOperation("队列操作结果未知。")
            m.changed()
