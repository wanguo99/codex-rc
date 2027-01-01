"""Create blank threads on one disposable Python target. Use --narrow for touch.

The default --case immediate reloads after the accepted receipt. --case rendered
also requires the original item to have reached the screen before reloading.
--cancel-reload makes the first document navigation return HTTP 204 before
the normal reload. No API response is substituted.
"""

import argparse
import asyncio
from contextlib import nullcontext, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4

import runtime_pair_targets
from fe13_quota_navigation_pair import truncated_body
from plan_target import PlanTarget, READS
from rust_fixture import ACTIVE, SAVED
from single_target import run

EXAMPLE = "/workspace/example"
TEXT = "first saved fixture message"
TURN = "blank-first-turn"


class BlankTarget(PlanTarget):
    sequence = ("first", "file", "reuse", "gone", "ordinary", "ready")

    def __init__(self, home):
        super().__init__(home)
        self.created = []
        self.operations = []
        self.errors = []
        self.pages = []
        self.items = []
        self.checks = []

    @property
    def stage(self):
        return self.observed[-1] if self.observed else "link"

    async def advance(self, step):
        if step == "gone":
            assert len(self.created) == 2 and not self.items
            assert self.saved == {ACTIVE, SAVED} and self.loaded == {ACTIVE, *self.created}
            for ident in self.created:
                self.loaded.remove(ident)
                await self.emit("thread/deleted", threadId=ident)

    def meta(self, thread):
        meta = super().meta(thread)
        if thread in self.created:
            n = self.created.index(thread) + 1
            meta.update(name=f"Blank fixture {n}", cwd=EXAMPLE if n < 3 else self.cwd)
        return meta

    async def handle(self, ws):
        class Native:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    frame = json.loads(raw)
                    method = frame.get("method")
                    params = frame.get("params", {})
                    ident = params.get("threadId")
                    if method == "thread/turns/list" and ident in self.created and ident not in self.saved:
                        # Same error code, but only a precise unmaterialized history can be an empty page.
                        ordinary = self.stage == "ordinary"
                        message = (
                            "synthetic ordinary read failure"
                            if ordinary
                            else f"thread {ident} is not materialized yet; "
                            "thread/turns/list is unavailable before first user message"
                        )
                        self.frames.append(frame)
                        self.errors.append((ident, self.stage, ordinary))
                        error = {"code": -32600, "message": message}
                        await ws.send(json.dumps({"id": frame["id"], "error": error}))
                        continue
                    yield raw

        await super().handle(Native())

    async def rpc(self, ws, method, params):
        stage = self.stage
        ident = params.get("threadId")
        if method == "model/list":
            return {"data": []}
        if method == "thread/list":
            if cwd := params.get("cwd"):
                assert params["useStateDbOnly"]
                self.operations.append((stage, "lookup", cwd))
                return {"data": [self.meta(i) for i in self.saved if self.meta(i)["cwd"] == cwd]}
            if "includedThreadIds" not in params:
                self.pages.append((stage, params.get("cursor")))
                # No recently created thread is in the saved catalog until the first message.
                if params.get("cursor"):
                    assert params["cursor"] == "tail"
                    return {"data": [self.meta(SAVED)]}
                return {"data": [self.meta(i) for i in sorted(self.saved - {SAVED})], "nextCursor": "tail"}
        if method == "thread/read" and ident in self.created:
            assert params == {"threadId": ident, "includeTurns": False}
            self.operations.append((stage, "read", ident))
        if method == "fs/getMetadata":
            self.operations.append((stage, "metadata", params["path"]))
            return {"isDirectory": stage != "file", "isFile": stage == "file", "isSymlink": stage == "link"}
        if method == "thread/start":
            self.operations.append((stage, "create", params["cwd"]))
            tid = str(uuid4())
            self.loaded.add(tid)
            self.created.append(tid)
            return {"thread": self.meta(tid)}
        if method == "turn/start":
            assert stage == "ready" and ident == self.created[2] and not self.items
            item = {
                "id": "first-item",
                "type": "userMessage",
                "content": params["input"],
                "clientId": params["clientUserMessageId"],
            }
            self.items.append(item)
            self.saved.add(ident)
            turn = {"id": TURN, "status": "inProgress", "items": []}
            await self.emit("turn/started", threadId=ident, turn=turn)
            await self.emit("item/completed", threadId=ident, turnId=TURN, item=item)
            await self.emit("turn/completed", threadId=ident, turn=dict(turn, status="completed"))
            return {"turn": turn}
        if method == "thread/turns/list" and ident in self.created:
            assert self.items and ident == self.created[2]
            return {"data": [{"id": TURN, "items": [], "itemsView": "notLoaded", "status": "completed"}]}
        if method == "thread/items/list" and ident in self.created:
            items = self.items if ident in self.saved else []
            return {"data": [{"turnId": TURN, "item": i} for i in items]}
        return await super().rpc(ws, method, params)

    def check(self, name, scope):
        line = sys._getframe(1).f_lineno
        path = f"scripts/frontend_acceptance/fe13_blank_pair.py:{line}"
        self.checks.append({"id": name, "scope": scope, "check": path})

    def verify(self, mode):
        assert mode == "python" and tuple(self.observed) == self.sequence
        first, second, last = self.created
        assert self.auth and self.paths and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert self.loaded == {ACTIVE, last} and self.saved == {ACTIVE, SAVED, last}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] and not p["archived"] for p in self.calls("thread/list"))
        assert {f.get("method") for f in self.frames} <= READS | {
            "model/list",
            "fs/getMetadata",
            "thread/start",
            "turn/start",
        }
        assert ("first", None) in self.pages and ("first", "tail") in self.pages
        self.check("F11-002.native", "前两个空会话只在已加载集合，未加入原生已保存目录，读取包含下一页")
        assert self.calls("fs/getMetadata") == [{"path": EXAMPLE}] * 4 + [{"path": self.cwd}]
        assert self.calls("thread/start") == [{"cwd": EXAMPLE}] * 2 + [{"cwd": self.cwd}]
        assert [step for step in self.operations if step[1] != "read"] == [
            ("link", "metadata", EXAMPLE),
            ("first", "metadata", EXAMPLE),
            ("first", "create", EXAMPLE),
            ("file", "lookup", EXAMPLE),
            ("file", "metadata", EXAMPLE),
            ("reuse", "lookup", EXAMPLE),
            ("reuse", "metadata", EXAMPLE),
            ("reuse", "create", EXAMPLE),
            ("gone", "lookup", EXAMPLE),
            ("ordinary", "lookup", self.cwd),
            ("ordinary", "metadata", self.cwd),
            ("ordinary", "create", self.cwd),
        ]
        self.check(
            "F11-018.native", "两路创建均按原路径核验，链接、文件各拒一次，三次合法创建均仅提交工作目录"
        )
        for step in ("file", "reuse"):
            start = self.operations.index((step, "lookup", EXAMPLE))
            stop = self.operations.index((step, "metadata", EXAMPLE))
            assert (step, "read", first) in self.operations[start + 1 : stop]
        gone = self.operations.index(("gone", "lookup", EXAMPLE))
        assert first != second and not any(s == "gone" and k == "read" for s, k, _ in self.operations[gone:])
        self.check(
            "F11-006.native",
            "两次常用目录查无记录后轻量重读第一条空会话。两条均被合成删除后，旧目录不再核验或创建",
        )
        assert {
            (first, "first", False),
            (second, "reuse", False),
            (last, "ordinary", True),
            (last, "ready", False),
        } <= set(self.errors)
        [write] = self.calls("turn/start")
        operation = write["clientUserMessageId"]
        assert write == {
            "threadId": last,
            "clientUserMessageId": str(UUID(operation)),
            "input": [{"type": "text", "text": TEXT}],
        }
        assert any(
            p.get("threadId") == last and p.get("turnId") == TURN for p in self.calls("thread/items/list")
        )
        self.check(
            "F16-011.native",
            "空会话未落盘与普通错误均返回 -32600，用户明确发送后仅第三条收到一次原生输入，随后按轮读取正文",
        )


def delay_reload(
    host, milliseconds, hold_limits, observed, cancel_first=False, *, hold_body=False, cut_body=False
):
    """Control the first navigation and the timing of one real limits read."""
    serve = runtime_pair_targets.serve
    reloading = asyncio.Event()

    def wrap(app, listener, cert, key):
        assert listener.getsockname()[0] == "127.0.0.1"

        async def delayed(scope, receive, send):
            if scope["type"] != "http" or scope["method"] != "GET":
                return await app(scope, receive, send)
            path = scope["path"]
            if path == "/" and host.calls("turn/start"):
                # Reconnection also checks the static entry with credentials omitted.
                # This fetch must neither trip nor satisfy a document navigation gate.
                headers = dict(scope["headers"])
                if headers.get(b"sec-fetch-dest") == b"empty" and b"cookie" not in headers:
                    observed["entryReads"] = observed.get("entryReads", 0) + 1
                    return await app(scope, receive, send)
                observed["reloads"] += 1
                if observed["reloads"] == 1 or not cancel_first:
                    reloading.set()
                    await asyncio.sleep(milliseconds / 1000)
                    if cancel_first:
                        await send({"type": "http.response.start", "status": 204, "headers": []})
                        await send({"type": "http.response.body", "body": b""})
                        observed["cancelled"] += 1
                        return
            if not (
                hold_limits and path.endswith("/limits") and not reloading.is_set() and not observed["held"]
            ):
                return await app(scope, receive, send)

            if cut_body:
                observed["held"] += 1
                await truncated_body(app, scope, receive, send, reloading)
                observed["truncated"] = 1
                return

            async def after_reload(message):
                if message["type"] == "http.response.start" and not observed["held"]:
                    assert message["status"] == 200 and not reloading.is_set()
                    observed["held"] += 1
                    if hold_body:
                        # Release the real headers before navigation, leaving the
                        # original body unread on the wire until the next send.
                        await send(message)
                    await asyncio.wait_for(reloading.wait(), timeout=9)
                    await asyncio.sleep(0.06)
                    if hold_body:
                        return
                await send(message)

            return await app(scope, receive, after_reload)

        return serve(delayed, listener, cert, key)

    return patch.object(runtime_pair_targets, "serve", wrap)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--case", choices=("immediate", "rendered"), default="immediate")
    parser.add_argument("--reload-ms", type=int, default=0, help="Delay only the document after turn/start")
    parser.add_argument(
        "--cancel-reload", action="store_true", help="Cancel the first document load with a 204, then reload"
    )
    hold = parser.add_mutually_exclusive_group()
    hold.add_argument(
        "--hold-limits", action="store_true", help="Hold the first limits response until reload"
    )
    hold.add_argument(
        "--hold-limits-body", action="store_true", help="Release 200 headers and delay only the limits body"
    )
    hold.add_argument(
        "--cut-limits-body",
        action="store_true",
        help="Truncate the first H064 body during cancelled navigation",
    )
    parser.add_argument(
        "--observe-reconnect", action="store_true", help="Separate WSS disconnect and 30 s quota gate probe"
    )
    args = parser.parse_args()
    if args.observe_reconnect and not args.cut_limits_body:
        parser.error("The reconnect probe requires --cut-limits-body")
    if args.cut_limits_body and not args.cancel_reload:
        parser.error("The interrupted read requires --cancel-reload")
    hold_body = args.hold_limits_body or args.cut_limits_body
    if args.reload_ms < 0:
        parser.error("Use a non-negative reload delay")
    hold_limits = args.hold_limits or hold_body
    if args.cancel_reload and (args.case != "immediate" or not hold_limits):
        parser.error("The cancelled navigation needs --case immediate with a held limits read")
    if not __debug__:
        parser.error("Run with assertions enabled")
    with TemporaryDirectory(prefix="blank-") as folder:
        home = Path(folder)
        host = BlankTarget(home / "alpha")
        # Keep per-attempt observations separate from fixed browser and native checks.
        events = home / "blank-events.json"
        env = {"RC_FE13_BLANK_CASE": args.case, "RC_FE13_BLANK_EVENTS": str(events)}
        env["RC_FE13_CANCEL_RELOAD"] = str(int(args.cancel_reload))
        env["RC_FE13_LIMITS_BODY"] = str(int(hold_body))
        env["RC_FE13_QUOTA_RECONNECT"] = str(int(args.observe_reconnect))
        report = StringIO()
        passed = False
        timing = dict(delayMs=args.reload_ms, reloads=0, held=0)
        if args.cancel_reload:
            timing["cancelled"] = 0
        slow = args.reload_ms or hold_limits
        timing_scope = (
            delay_reload(
                host,
                args.reload_ms,
                hold_limits,
                timing,
                args.cancel_reload,
                hold_body=hold_body,
                cut_body=args.cut_limits_body,
            )
            if slow
            else nullcontext()
        )
        try:
            with timing_scope, patch.dict(os.environ, env), redirect_stdout(report):
                asyncio.run(run(home, None, args.narrow, lambda _: host, "fe13_blank_pair.mjs"))
            if slow:
                assert timing["held"] == int(hold_limits)
                if args.cut_limits_body:
                    assert timing["truncated"] == 1
                if args.cancel_reload:
                    assert timing["reloads"] == 2 and timing["cancelled"] == 1
                else:
                    assert timing["reloads"] == 1
            passed = True
        finally:
            if report.getvalue():
                result = json.loads(report.getvalue())
                counts = json.loads(events.read_text()) if events.is_file() else {}
                assert all(type(v) is int and v >= 0 for v in counts.values())
                if slow:
                    result["timing"] = timing
                if not passed:
                    result.setdefault("failed", "native")
                print(
                    json.dumps(
                        dict(result, case=args.case, events=counts, serviceChecks=host.checks),
                        ensure_ascii=False,
                    )
                )


if __name__ == "__main__":
    main()
