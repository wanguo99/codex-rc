"""Read policy on one disposable Python + SSH target. Only the synthetic active row is attached."""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from codex_rc.sessions import SessionManager
from interaction_pair import InteractionTarget, READS
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run

PART, END, ARCHIVE = (str(uuid4()) for _ in range(3))
NAMES = {SAVED: "full", PART: "partial", END: "end", ARCHIVE: "archive"}
DELTA = "逐字跟进" * 128
DEFER = {"commandExecution": True, "mcpToolCall": True}


def message(ident, text, turn="latest"):
    return {"turnId": turn, "item": {"type": "agentMessage", "id": ident, "text": text}}


class ReadTarget(InteractionTarget):
    def __init__(self, home):
        super().__init__(home)
        self.pending = None
        self.saved = {ACTIVE, SAVED, PART, END}
        self.checks = []
        self.deltas = []

    def meta(self, thread):
        data = super().meta(thread)
        if thread in NAMES:
            data["name"] = "alpha " + NAMES[thread]
        return data

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            allowed = {ARCHIVE} if params["archived"] else self.saved
            ids = params.get("includedThreadIds", sorted(allowed))
            return {"data": [] if params.get("searchTerm") else [self.meta(i) for i in ids if i in allowed]}
        tid = params.get("threadId")
        if tid not in NAMES:
            return await super().rpc(ws, method, params)
        if method == "thread/turns/list":
            turn = "earlier" if params.get("cursor") else "latest"
            older = "previous" if tid in (SAVED, PART) and turn == "latest" else None
            row = {"id": turn, "status": "completed", "itemsView": "notLoaded", "items": []}
            return {"data": [row], "nextCursor": older}
        if method != "thread/items/list":
            self.errors.append("method")
            return {}
        turn = params.get("turnId")
        if not turn and "cursor" not in params:
            return {"data": []}  # Catalogue timestamps
        if tid == END:
            # Opening the single turn and explicitly searching it use the same native rows.
            return {
                "data": [
                    message("last", "Only reply"),
                    message("wildcard", "CAFÉ A0B"),
                    message("reversed", "A.B CAFÉ"),
                    message("exact", "CAFÉ A.B"),
                ]
            }
        if not turn:
            # The regex near miss and two separate items must never match the combined query.
            return {
                "data": [
                    message("other", "CAFE\u0301 lunar axbxcxd"),
                    message("left", "LUNAR café"),
                    message("right", "a.b.c.d"),
                    message("hit", "CAFE\u0301 LUNAR A.B.C.D"),
                ]
            }
        if turn == "earlier":
            return {"data": [message("prior", "Prior reply", turn)]}
        if tid == PART:
            start = int(params["cursor"] or 0)
            end = min(31, start + params["limit"])
            return {
                "data": [message(f"p{i}", f"Partial reply {i}") for i in range(start, end)],
                "nextCursor": str(end) if end < 31 else None,
            }
        command = {"id": "run", "type": "commandExecution", "command": "Example tool", "status": "completed"}
        if not params.get("deferOutput"):
            command["aggregatedOutput"] = "Tool result"
        return {
            "data": [
                message("answer", "Full reply"),
                {"turnId": turn, "item": command, "outputDeferred": bool(params.get("deferOutput"))},
            ]
        }

    async def stage(self, action):
        assert not self.steps and action == "stream"
        self.steps.append(action)
        for char in DELTA:
            await self.append(char)

    def check(self, ident, valid, scope):
        assert valid, ident
        ref = f"scripts/frontend_acceptance/fe13_reads_pair.py:{sys._getframe(1).f_lineno}"
        self.checks.append({"id": ident, "check": ref, "scope": scope})

    def verify(self, mode):
        assert mode == "python" and self.auth and set(self.paths) == {self.expected_path}
        assert not self.unexpected and not self.errors and not self.responses
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED, PART, END}
        assert all(cmd == "/usr/bin/id -u" for cmd in self.commands)
        assert {f["method"] for f in self.frames} <= READS | {"thread/unsubscribe"}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] for p in self.calls("thread/list"))
        self.check(
            "F14-021.native",
            self.steps == ["stream"] and self.deltas == list(DELTA),
            "512 个逐字原生增量均被接纳，控制序号与目录修订逐次保持原值。",
        )
        items = self.calls("thread/items/list")
        cold = [p for p in items if p["threadId"] in NAMES and p.get("turnId")]
        assert all(p["deferImages"] and p["sortDirection"] == "desc" for p in cold)
        full = [p for p in cold if p["threadId"] == SAVED]
        self.check(
            "F16-015.native",
            [p["turnId"] for p in full] == ["latest", "earlier", "latest"]
            and all(p["deferOutput"] == DEFER for p in full[:2])
            and "deferOutput" not in full[2],
            "同一历史会话两次正文读取延迟命令和 MCP 输出，仅明确读取最新轮活动时省略延迟标志。",
        )
        self.check(
            "F16-020.native",
            [
                (p["threadId"], p.get("cursor"))
                for p in self.calls("thread/turns/list")
                if p["threadId"] in NAMES
            ]
            == [(SAVED, None), (SAVED, "previous"), (PART, None), (END, None)]
            and [(p["cursor"], p["limit"]) for p in cold if p["threadId"] == PART]
            == [(None, 4), ("4", 16), ("20", 10)]
            and sum(p["threadId"] == END for p in cold) == 1,
            "完整、有轮内续页、无更多三种首读的原生轮次请求为 2/1/1，部分页读取 4+16+10 条。",
        )
        self.check(
            "F16-029.native",
            [(p["threadId"], p["cursor"]) for p in items if "cursor" in p and not p.get("turnId")]
            == [(END, None), (ARCHIVE, None)]
            and any(
                p["archived"] and p.get("includedThreadIds") == [ARCHIVE] for p in self.calls("thread/list")
            ),
            "普通及归档检索各一次，归档范围按当前账号精确复查，未恢复历史会话。",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Run unprivileged with assertions enabled")
    with TemporaryDirectory(prefix="reads-") as home:
        host = ReadTarget(Path(home) / "alpha")
        event = SessionManager.event

        def observe(manager, msg, seq):
            last = manager.last_seq
            before = (manager.last_control_seq, manager.catalog_revision)
            event(manager, msg, seq)
            if msg["method"] == "item/agentMessage/delta":
                p = msg["params"]
                # Observe after normal handling. Report mismatches in verify(), outside the transport.
                accepted = last < manager.last_seq == seq
                selected = (p.get("threadId"), p.get("turnId"), p.get("itemId")) == (ACTIVE, TURN, "answer")
                stable = before == (manager.last_control_seq, manager.catalog_revision)
                host.deltas.append(p.get("delta") if accepted and selected and stable else None)

        output, complete = StringIO(), False
        try:
            with patch.object(SessionManager, "event", observe), redirect_stdout(output):
                asyncio.run(run(Path(home), None, args.narrow, lambda _: host, "fe13_reads_pair.mjs"))
            complete = True
        finally:
            if output.getvalue():
                report = json.loads(output.getvalue())
                if not complete:
                    report.setdefault("failed", "native")
                print(json.dumps(dict(report, serviceChecks=host.checks), ensure_ascii=False))


if __name__ == "__main__":
    main()
