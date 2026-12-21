"""Route only native approvals from a verified live subtree to its loaded root."""

from __future__ import annotations

import asyncio
from time import monotonic

from .domain import APPROVALS, PERMISSION, Conflict
from .rpc import RpcError
from .session_scan import (
    SPAWN_SOURCE,
    InvalidNativeResponse,
    catalog_page,
    read_thread,
    spawn_parent,
    waiting_for_approval,
)

APPROVAL_METHODS = APPROVALS | {PERMISSION}
MAX_DEPTH = 100  # One bounded current-account membership query at dispatch.


class ChildApprovals:
    def __init__(self):
        self.paths: dict[str, tuple[str, ...]] = {}
        self.retry_at: dict[str, float] = {}

    def current(self, manager, path):
        return (
            manager.child_approvals is self
            and self.paths.get(path[0]) == path
            and path[-1] in manager.verified
            and path[-1] in manager.states
            and all(manager.allowed(ident) for ident in path)
        )

    def _replace(self, manager, paths):
        for child, old in self.paths.items():
            if paths.get(child) == old:
                continue
            self.retry_at.pop(child, None)
            root = manager.states.get(old[-1])
            if not root:
                continue
            root.waiting_children.discard(child)
            for key, request in list(root.pending.items()):
                if request.approval_path == old:
                    del root.pending[key]
            for item in list(root.approval_items):
                if item[0] == child:
                    del root.approval_items[item]
        self.paths = paths

    def closed(self, manager, ident):
        self._replace(manager, {key: path for key, path in self.paths.items() if ident not in path})

    def clear_hint(self, manager, root, child):
        # An end-of-wait notification cancels an in-flight replay preflight.
        # It does not resolve any real request, which requires its exact ID.
        self.retry_at.pop(child, None)
        if child in root.waiting_children:
            root.waiting_children.remove(child)
            manager.changed()

    def reconcile(self, manager, snapshot, starting_seq):
        """Only join IDs present in this complete loaded/current-account scan."""
        paths = {}
        for child in snapshot.spawn_parents:
            chain = [child]
            while chain[-1] in snapshot.spawn_parents and len(chain) <= MAX_DEPTH:
                parent = snapshot.spawn_parents[chain[-1]]
                if parent in chain:
                    break
                chain.append(parent)
            root = chain[-1]
            if (
                root in snapshot.threads
                and root in manager.verified
                and root not in snapshot.spawn_parents
                and all(manager.allowed(i) and manager.removed_at.get(i, 0) <= starting_seq for i in chain)
            ):
                paths[child] = tuple(chain)
        changed = self.paths != paths
        self._replace(manager, paths)
        for child, path in paths.items():
            if child not in snapshot.waiting_children:
                self.clear_hint(manager, manager.states[path[-1]], child)
        return changed

    def event(self, manager, ident, msg):
        """Never forward a child's turns, chat messages, questions or command output."""
        method, params = msg["method"], msg.get("params") or {}
        if params.get("threadId") != ident:
            return
        approval = type(msg.get("id")) in (str, int) and method in APPROVAL_METHODS
        status = method == "thread/status/changed" and "id" not in msg
        waiting = status and waiting_for_approval(params)
        path = self.paths.get(ident)
        if not path or not self.current(manager, path):
            if approval or waiting:
                # Do not retain any unverified payload. A fresh scan can obtain
                # the outstanding server request from the native replay queue.
                manager.scan_wakeup.set()
            return
        root = manager.states[path[-1]]
        if approval:
            root.record_request(msg, path=path)
            for request in root.pending.values():
                if request.approval_path == path and request.request_id == msg["id"]:
                    manager.on_notice(root.id, "approval", request.key)
                    break
            root.waiting_children.discard(ident)
            self.retry_at.pop(ident, None)
            manager.changed()
        elif status:
            if waiting and not any(p.approval_path == path for p in root.pending.values()):
                manager.scan_wakeup.set()
            elif not waiting:
                self.clear_hint(manager, root, ident)
        elif "id" not in msg and method in ("item/fileChange/patchUpdated", "item/started", "item/completed"):
            item = params.get("item")
            if method == "item/fileChange/patchUpdated":
                item = {"type": "fileChange", "id": params.get("itemId"), "changes": params.get("changes")}
            if isinstance(item, dict) and item.get("type") in ("fileChange", "commandExecution"):
                root.remember_approval_item(params.get("turnId"), item, source=ident)
                if any(p.approval_path == path for p in root.pending.values()):
                    manager.changed()

    async def replay(self, manager, waiting, check, deadline):
        """Rejoin only loaded children with an outstanding approval and no live request."""
        rpc = manager.rpc
        deadline = min(deadline, monotonic() + 3)
        for child in sorted(waiting, key=lambda key: self.retry_at.get(key, 0)):
            path = self.paths.get(child)
            if not path or not self.current(manager, path):
                continue
            root = manager.states[path[-1]]
            if self.retry_at.get(child, 0) > monotonic():
                continue
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            attempt = monotonic() + 5

            def missing():
                return (
                    self.current(manager, path)
                    and manager.states.get(root.id) is root
                    and root.attached
                    and not any(p.approval_path == path for p in root.pending.values())
                )

            def authorize():
                check()
                if not missing() or self.retry_at.get(child) != attempt:
                    raise Conflict("子代理审批状态已变化。")

            if not missing():
                continue
            self.retry_at[child] = attempt
            try:
                async with asyncio.timeout(min(remaining, 2)):
                    check()
                    data, _ = await rpc.request("thread/read", {"threadId": child, "includeTurns": False})
                    meta = read_thread(data, child)
                    if spawn_parent(meta) != path[1]:
                        raise InvalidNativeResponse()
                    if not waiting_for_approval(meta):
                        self.clear_hint(manager, root, child)
                        continue
                    authorize()
                    result, _ = await rpc.request(
                        "thread/resume", {"threadId": child, "excludeTurns": True}, before_send=authorize
                    )
                    if spawn_parent(read_thread(result, child)) != path[1]:
                        raise InvalidNativeResponse()
            except InvalidNativeResponse:
                check()
                self.closed(manager, child)
                manager.changed()
                continue
            except (Conflict, RpcError, ConnectionError, TimeoutError):
                check()
            # The server can replay after its resume response. Until then,
            # display only a non-actionable indication on this root.
            if missing() and self.retry_at.get(child) == attempt and child not in root.waiting_children:
                root.waiting_children.add(child)
                manager.changed()

    async def verify_dispatch(self, manager, path):
        """Recheck the entire relation against the current account before answering."""
        params = manager.saved_params()
        params.update(
            ancestorThreadId=path[-1],
            includedThreadIds=list(path[:-1]),
            sourceKinds=[SPAWN_SOURCE],
            limit=MAX_DEPTH,
        )
        parents = dict(zip(path[:-1], path[1:], strict=True))
        found = set()
        seen = set()
        while self.current(manager, path):
            rows, cursor = catalog_page(await manager.rpc.call("thread/list", params), seen)
            for row in rows:
                ident = row["id"]
                if (
                    ident not in parents
                    or spawn_parent(row) != parents[ident]
                    or (ident == path[0] and not waiting_for_approval(row))
                ):
                    manager.scan_wakeup.set()
                    raise Conflict("子代理审批状态已变化。")
                found.add(ident)
            if not cursor:
                if found == parents.keys() and self.current(manager, path):
                    return
                break
            params["cursor"] = cursor
        manager.scan_wakeup.set()
        raise Conflict("子代理会话归属已变化。")
