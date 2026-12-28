"""Open one server-issued link with an in-memory transport, never contacting a provider."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import patch

from codex_rc.server.notifications import Notifications
from plan_fixture import READS, PlanTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class NoticeTarget(PlanTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.loaded.add(SAVED)
        self.outbox = asyncio.Queue()
        self.delivered = []

    @asynccontextmanager
    async def listen(self):
        async def receive(service, user, device, data, ticket, kind, valid=None):
            # Preserve real foreground, current-device and recipient checks.
            if not valid or not await valid() or not service.current(user, device, data):
                return "failed"
            if kind != "complete" or data.get("barkKey") != "fixture-only" or not ticket:
                return "failed"
            self.delivered.append(kind)
            self.outbox.put_nowait(ticket)
            return "bark"

        with (
            patch.object(Notifications, "send", receive),
            patch(
                "codex_rc.server.notifications.post",
                side_effect=AssertionError("External notification disabled"),
            ) as blocked,
        ):
            async with super().listen():
                yield self
            blocked.assert_not_called()

    async def notify(self, reader, writer):
        # Private socket from PlanTarget. The ticket stays in memory between
        # the native event and this disposable browser on the same device.
        try:
            if self.observed or await asyncio.wait_for(reader.readline(), 5) != b"completion\n":
                return
            self.observed.append("completion")
            turn = {"id": "paired-completion", "status": "inProgress", "items": []}
            await self.emit("turn/started", threadId=SAVED, turn=turn)
            await self.emit("turn/completed", threadId=SAVED, turn={**turn, "status": "completed"})
            ticket = await asyncio.wait_for(self.outbox.get(), 10)
            writer.write(ticket.encode("ascii"))
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            final = len(self.calls(method)) > 1
            return {
                "goal": {
                    "threadId": ACTIVE,
                    "objective": "refreshed original goal" if final else "original goal",
                    "status": "paused",
                    "updatedAt": 121 if final else 120,
                }
            }
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] in self.loaded for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert not self.responses and not self.unexpected
        assert {f.get("method") for f in self.frames} <= READS
        assert self.observed == (["completion"] if mode == "python" else [])
        assert self.delivered == (["complete"] if mode == "python" else [])
        assert [q["threadId"] for q in self.calls("thread/goal/get")] == (
            [ACTIVE, ACTIVE] if mode == "python" else []
        )


if __name__ == "__main__":
    run_single(NoticeTarget, "plan_notice_pair.mjs", __doc__)
