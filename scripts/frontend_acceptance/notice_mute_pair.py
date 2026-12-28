"""Exercise ticket expiry on a disposable Python origin, replacing the provider before startup."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from unittest.mock import patch

import runtime_pair_targets
from rust_fixture import ACTIVE
from single_target import run_single
from transcript_pair import ReaderTarget


class TicketTarget(ReaderTarget):
    preview = False
    expected = ["issue", "before", "during", "drain", "issue"]

    @asynccontextmanager
    async def listen(self):
        self.bad = False
        self.posts, self.held, self.steps = [], [], []
        path = self.root / "n"
        create = runtime_pair_targets.create_app

        def capture(config):
            app = create(config)
            self.service = app.state.notifications
            return app

        async with super().listen(), await asyncio.start_unix_server(self.notice, path=path):
            with (
                patch.dict(os.environ, {"RC_NOTICE_SOCKET": str(path)}),
                patch.object(runtime_pair_targets, "create_app", capture),
                patch("codex_rc.server.notifications.post", self.intercept),
            ):
                yield self

    def intercept(self, url, headers, body):
        # This is the entire transport. Never forward or log the posted request.
        if url != "https://api.day.app/push" or headers != {"Content-Type": "application/json"}:
            self.bad = True
            return 400
        origin, sep, ticket = json.loads(body).get("url", "").partition("/#notice=")
        if origin not in self.service.config.origins or not sep or len(ticket) != 32:
            self.bad = True
            return 400
        self.posts.append(ticket)
        return 200

    async def step(self, name):
        assert self.expected[len(self.steps)] == name
        service = self.service
        for _ in range(150):
            if not service.visible_tabs:
                break
            await asyncio.sleep(0.02)
        assert not service.visible_tabs
        if name in ("during", "drain"):
            assert not service.links
            assert all(key in service.seen and service.seen[key] is None for _, key in self.held)
        if name == "drain":
            assert len(self.held) == 2
            for event in self.held:
                await service.deliver(*event)
            self.held.clear()
            assert not service.links and len(self.posts) == 1
            return True

        # Withhold two entries immediately after enqueue, before the next
        # event-loop tick. Resume the unmodified delivery once mute is off.
        (entry,) = service.connections.active.values()
        assert service.queue.empty()
        service.enqueue(entry, ACTIVE, "complete", "fixture-" + str(len(self.steps)))
        event = service.queue.get_nowait()
        try:
            assert service.seen[event[1]]
            if name == "issue":
                count = len(self.posts)
                await service.deliver(*event)
                assert len(self.posts) == count + 1
                assert self.posts[-1] in service.links
                return self.posts[-1]
            self.held.append(event)
            return True
        finally:
            service.queue.task_done()

    async def notice(self, reader, writer):
        try:
            name = (await asyncio.wait_for(reader.readline(), 5)).decode().strip()
            result = await self.step(name)
            self.steps.append(name)
            writer.write(json.dumps(result).encode())
            await writer.drain()
        except Exception:
            self.bad = True
        finally:
            writer.close()
            await writer.wait_closed()

    def verify(self, mode):
        super().verify(mode)
        assert not self.bad and not self.held
        assert self.steps == (self.expected if mode == "python" else [])
        assert len(self.posts) == self.steps.count("issue")


if __name__ == "__main__":
    run_single(TicketTarget, "notice_mute_pair.mjs", __doc__)
