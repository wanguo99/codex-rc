"""P2-03 active snapshots, history, scan health and subscriptions over isolated TLS."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import secrets
import tempfile
from time import monotonic
from uuid import uuid4

from rust_cli import free_port
from rust_contract import checked, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, TURN, eventually, login, success, workbench
from test_rust_accounts import rotate
from test_rust_control import ControlFixture
from test_rust_shared_reads import Host

FIRST, LAST = sorted([str(uuid4()), str(uuid4())])
RECENT = [ACTIVE] + [str(uuid4()) for _ in range(36)]
TITLE = "目录" * 64
ANSWER = "多行\n" + " 回答  " * 72


class Directory(Host):
    def __init__(self, root):
        super().__init__(root)
        self.loaded = {ACTIVE}
        self.bad = False
        self.diagnostics = False
        self.view = ""

    @staticmethod
    def kind(frame):
        method = frame.get("method")
        params = frame.get("params", {})
        if method == "thread/list" and "includedThreadIds" not in params:
            return "history"
        if method == "thread/read" and params["threadId"] == LAST:
            return "last"
        return method

    async def rpc(self, ws, method, params):
        if self.view == "pages" and method == "thread/list" and "includedThreadIds" not in params:
            start = int(params.get("cursor") or 0)
            end = min(start + params["limit"], len(RECENT))
            data = [
                self.meta(RECENT[i]) | {"updatedAt": i + 1, "recencyAt": 1000 - i} for i in range(start, end)
            ]
            return {"data": data, "nextCursor": str(end) if end < len(RECENT) else None}
        if self.view == "preview" and method == "thread/items/list":
            return {
                "data": [{"turnId": TURN, "item": {"type": "agentMessage", "id": "answer", "text": ANSWER}}]
            }
        if method == "thread/items/read":
            return {"data": []}
        if method == "thread/loaded/list":
            return {"data": sorted(self.loaded)}
        if method == "thread/read" and params["threadId"] == ACTIVE and self.bad:
            return {"thread": self.meta(ACTIVE) | {"id": SAVED}}
        return await ControlFixture.rpc(self, ws, method, params)

    def meta(self, thread):
        meta = super().meta(thread)
        if self.view == "preview":
            meta.update(name=TITLE, preview="Old index")
        return meta

    def attached(self):
        return sorted(p["threadId"] for p in self.calls("thread/resume"))

    def watchers(self):
        return workbench(self.client, self.url, self.state, self.client.headers["X-RC-Device"])

    async def active(self, ids, complete=True):
        page = success(await self.client.get(self.base + "/active-threads", timeout=3))
        check(
            page["epoch"] == self.epoch
            and page["nextCursor"] is None
            and page["loadedComplete"] is complete
            and page["loadedIds"] == sorted(ids)
            and {row["id"] for row in page["threads"]} == set(ids),
            ("verified active view", len(page["loadedIds"]), page["loadedComplete"]),
        )
        return page["threads"]

    async def scan(self):
        result = success(await self.client.post(self.base + "/scan", timeout=28))
        check(result["epoch"] == self.epoch, "unexpected scan epoch")
        return result

    async def health(self, error=None, failures=0, *, degraded=False):
        if not self.diagnostics:
            return
        report = success(await self.client.get("diagnostics"))
        row = next(t for t in report["targets"] if self.base == "targets/" + t["targetId"])
        state = row.get("scan")
        check(
            state
            and state["epoch"] == self.epoch
            and state["stale"] is bool(error)
            and bool(state["staleSince"]) is bool(error)
            and state["consecutiveFailures"] == failures
            and state["errorCode"] == error
            and state["degraded"] is degraded
            and state["lastSuccessAt"],
            ("scan health", state and state.get("errorCode"), state and state.get("consecutiveFailures")),
        )

    async def notification(self, ident):
        await self.broadcast({"method": "thread/started", "params": {"thread": self.meta(ident)}})

    async def attached_once(self, ident, seconds=3):
        async def found():
            return ident in self.attached()

        await eventually(found, seconds)
        check(self.attached().count(ident) == 1, "repeated automatic attach")

    @asynccontextmanager
    async def hold(self, kind, request):
        self.block = kind
        task = asyncio.create_task(request)
        try:
            await self.wait(1)
            yield task
        finally:
            self.block = None
            while self.held:
                await self.release()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def staging(h):
    h.saved.update([FIRST, LAST])
    h.loaded = {FIRST, LAST}
    async with h.hold("last", h.scan()) as task:
        check(h.attached() == [ACTIVE], "new attachment before final membership read")
        await h.active({ACTIVE})
        await h.release()
        result = await task
    check((result["added"], result["removed"], result["total"]) == (2, 1, 2), "whole-snapshot merge")
    await h.active(h.loaded)
    check(h.attached() == sorted({ACTIVE, FIRST, LAST}), "duplicate attachment")


async def timeout(h):
    # No individual call reaches 20s. The whole scan should still time out.
    start = monotonic()
    async with h.hold("thread/loaded/list", h.client.post(h.base + "/scan", timeout=28)) as task:
        await asyncio.sleep(11)
        h.block = "thread/read"
        await h.release()
        await h.wait(1)
        await asyncio.wait({task}, timeout=11.5)
        check(task.done(), "scan exceeded its combined deadline")
        response = await task
        elapsed = monotonic() - start
        check(
            19 <= elapsed <= 23
            and response.status_code == 503
            and response.json().get("code") == "TARGET_READ_UNAVAILABLE",
            ("whole-scan deadline", round(elapsed, 1), response.status_code),
        )
    await h.active(set(), False)
    await h.health("timeout", 1)
    await h.scan()
    await h.active({ACTIVE})
    check(h.attached() == [ACTIVE], "late read caused a new attachment")


async def isolation(h):
    h.loaded.add(SAVED)
    await h.scan()
    h.bad = True
    result = await h.scan()
    check((result["unreadable"], result["removed"], result["total"]) == (1, 0, 1), "partial scan")
    await h.active({SAVED}, False)
    await h.health("invalid_response", 1)
    for ident, expected in ((ACTIVE, "rejected"), (SAVED, "confirmed")):
        path = f"{h.base}/threads/{ident}"
        controls = success(await h.client.get(path + "/control"))
        check(controls["serialMessages"] is (ident == SAVED), "held thread write authority")
        body = {"operationId": str(uuid4()), "connectionEpoch": h.epoch}
        receipt = success(await h.client.post(path + "/resume", json=body))
        check(receipt["state"] == expected, ("stale resume", receipt["state"]))
    h.bad = False
    await h.scan()
    await h.active(h.loaded)
    check(h.attached() == sorted(h.loaded), "stale read sent resume")


async def hints(h):
    h.bad = True
    await h.scan()
    await h.active(set(), False)
    await asyncio.sleep(15)
    await h.scan()
    await h.health("invalid_response", 2)
    await asyncio.sleep(16)
    h.bad = False
    result = await h.scan()
    check(
        result["added"] == 1 and h.attached() == [ACTIVE, ACTIVE], "retries extended the original stale hint"
    )
    await h.active({ACTIVE})


async def expiry(h):
    before = len(h.calls("thread/loaded/list"))
    await asyncio.sleep(31)
    check(len(h.calls("thread/loaded/list")) == before, "background discovery without a workbench")
    await h.active(set(), False)
    await h.health("expired", 0)
    result = await h.scan()
    check(result["added"] == 0 and h.attached() == [ACTIVE], "freshness expiry discarded continuity too soon")
    await h.active({ACTIVE})
    await h.health()


async def subscriptions(h):
    before = len(h.calls("thread/loaded/list"))
    async with h.watchers():

        async def started():
            return len(h.calls("thread/loaded/list")) > before

        # The first loaded list was already captured without the silent root.
        await eventually(started, 7)
        h.loaded.add(SAVED)
        await h.attached_once(SAVED, 8)
        async with h.watchers():
            h.loaded.update({FIRST, LAST})
            h.saved.add(FIRST)
            await h.notification(FIRST)
            await h.attached_once(FIRST)
            check(LAST not in h.attached(), "foreign root reached native resume")
        extra = str(uuid4())
        h.loaded.add(extra)
        h.saved.add(extra)
        await h.notification(extra)
        await h.attached_once(extra)
    await asyncio.sleep(0.6)
    before = len(h.calls("thread/loaded/list"))
    h.saved.add(LAST)
    await h.notification(LAST)
    await asyncio.sleep(6)
    check(
        len(h.calls("thread/loaded/list")) == before and LAST not in h.attached(),
        "last subscriber leaked scans",
    )
    await h.scan()
    await h.attached_once(LAST)


async def pages(h):
    history = h.base + "/threads"
    async with h.hold("history", h.client.get(history)) as task:
        before = len(h.calls("thread/list"))
        await h.active({ACTIVE})
        check(not task.done() and len(h.calls("thread/list")) == before, "active page touched history")
        h.block = None
        await h.release()
        first = success(await task)
    params = h.calls("thread/list")[before - 1]
    check(
        params["currentAccountOnly"]
        and not params["archived"]
        and params["limit"] == 30
        and params.get("sortKey") == "recency_at"
        and params.get("sortDirection") == "desc"
        and params.get("useStateDbOnly") is True,
        "history account and recency index",
    )
    check([row["id"] for row in first["threads"]] == RECENT[:30], "first page recency order")
    cursor = first["nextCursor"]
    check(cursor and cursor != "30", "missing scoped cursor")
    second = success(await h.client.get(history, params={"cursor": cursor}))
    check(
        not second["nextCursor"] and [row["id"] for row in second["threads"]] == RECENT[30:],
        "history continuation",
    )
    for limit in (1, 100):
        selected = success(await h.client.get(history, params={"limit": limit}))
        check([row["id"] for row in selected["threads"]] == RECENT[:limit], "page limit")
    for limit in (0, 101):
        response = await h.client.get(history, params={"limit": limit})
        check(response.status_code == 422, ("invalid page size", response.status_code))
    check(h.attached() == [ACTIVE], "history read woke a thread")


async def preview(h):
    first = (await h.active({ACTIVE}))[0]
    check(first["title"] == TITLE[:120], "title character limit")
    check(
        first["lastMessage"] == {"role": "agent", "preview": " ".join(ANSWER.split())[:160]}, "agent preview"
    )
    version = first["lastAgentVersion"]
    check(version and len(version) == 24, "missing last agent version")
    for label, item in (
        (
            "tool",
            {"id": "job", "type": "commandExecution", "status": "completed", "aggregatedOutput": "output"},
        ),
        ("user", {"id": "input", "type": "userMessage", "content": [{"type": "text", "text": "next"}]}),
    ):
        await h.emit("item/completed", turnId=TURN, item=item)
        await h.emit("thread/name/updated", threadName=label)

        async def renamed():
            row = (await h.active({ACTIVE}))[0]
            return row if row["title"] == label else None

        row = await eventually(renamed)
        expected = first["lastMessage"] if label == "tool" else {"role": "user", "preview": "next"}
        check(row["lastMessage"] == expected and row["lastAgentVersion"] == version, "agent version changed")


CASES = {
    fn.__name__: fn for fn in (pages, preview, staging, timeout, isolation, hints, expiry, subscriptions)
}


async def run(root, binary, dist, case, diagnostics, fixture=Directory):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with fixture(root).listen() as host:
        host.view = case.__name__
        host.running = host.view == "preview"
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (password, cert, _):
            async with login(url, cert.parent, password) as client:
                rotated = secrets.token_urlsafe(24)
                await rotate(client, password, rotated)
                host.another_device = lambda: login(url, cert.parent, rotated)
                target = success(await client.post(ENROLL, json=host.enrollment(False)))
                host.url, host.client, host.state = url, client, cert.parent
                host.epoch = target["connectionEpoch"]
                host.base = "targets/" + target["targetId"]
                host.diagnostics = diagnostics
                await host.scan()
                await host.active({ACTIVE})
                check(host.attached() == [ACTIVE], "initial verified attachment")
                await case(host)
                check(
                    len(host.auth) == 1
                    and not host.responses
                    and not host.unexpected
                    and not any(
                        host.calls(method)
                        for method in ("turn/start", "turn/interrupt", "turn/steer", "thread/archive")
                    ),
                    "unexpected native side effect",
                )


def main(cases, fixture=Directory):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--case", choices=cases, action="append")
    parser.add_argument(
        "--diagnostics", action="store_true", help="also require the diagnostics.scan projection"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--python-only", action="store_true")
    modes.add_argument("--candidate-only", action="store_true")
    args = parser.parse_args()
    if not args.python_only and not args.binary:
        parser.error("Rust binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    for binary in binaries:
        checked.clear()
        for name in args.case or cases:
            print("Rust" if binary else "Python", name, flush=True)
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(
                    run(
                        Path(tmp),
                        binary,
                        args.dist.resolve(strict=True),
                        cases[name],
                        args.diagnostics,
                        fixture,
                    )
                )
            print("PASS", name, flush=True)
        finish()
        print("operations", sorted(checked), flush=True)


if __name__ == "__main__":
    main(CASES)
