"""Private A fixture. Only synthetic clients, a test daemon and an in-memory notification sink."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from unittest.mock import patch

from codex_rc.server import notifications
from interaction_pair import InteractionTarget
import runtime_pair_targets
from rust_fixture import ACTIVE, TURN
from single_target import run_single


class Completion(InteractionTarget):
    phases = ("observe", "resolve", "complete", "finish")

    @asynccontextmanager
    async def listen(self):
        create = runtime_pair_targets.create_app
        self.posts = []
        self.deliveries = []
        self.arrivals = []

        def controlled(config):
            app = create(config)
            self.service = service = app.state.notifications
            (self.origin,) = config.origins
            enqueue = service.enqueue
            deliver = service.deliver

            def notice(entry, thread, kind, ident):
                if kind == "complete":
                    self.arrivals.append((entry.target, entry.manager.epoch, thread, kind, ident))
                enqueue(entry, thread, kind, ident)

            async def count(created, key):
                if key[3] == "complete":
                    self.deliveries.append(key)
                await deliver(created, key)

            app.state.connections.on_notice = notice
            service.deliver = count
            return app

        def fake_post(url, headers, body):
            self.posts.append(json.loads(body))
            return 200

        with (
            patch.object(notifications, "post", fake_post),
            patch.object(runtime_pair_targets, "create_app", controlled),
        ):
            async with super().listen():
                yield self

    async def subscribe(self):
        s = self.service
        await asyncio.wait_for(s.queue.join(), 2)
        async with asyncio.timeout(3):
            while True:
                with s.repo.db() as db:
                    devices = set(db.execute("SELECT user_id,device_id FROM web_sessions").fetchall())
                if len(devices) == 3 and sum(s.foreground(*d) for d in devices) == 2:
                    break
                await asyncio.sleep(0.025)
        (self.background,) = [d for d in devices if not s.foreground(*d)]
        self.visible = {tuple(d) for d in devices if s.foreground(*d)}
        assert len(self.visible) == 2 and len({u for u, _ in devices}) == 1
        with s.repo.db(write=True) as db:
            for user, device in devices:
                label = "visible" if s.foreground(user, device) else "background"
                s.save(db, user, device, dict(origin=self.origin, barkKey=label))
        keys = [k for k in s.seen if k[2:4] == (ACTIVE, "approval")]
        assert len(keys) == 1
        self.expected = (*keys[0][:3], "complete", TURN)
        assert not self.posts and not self.arrivals

    async def stage(self, action):
        assert action == self.phases[len(self.steps)]
        assert not self.responses
        self.steps.append(action)
        if action == "observe":
            assert self.pending and self.pending["id"] == 42 and self.running
            await self.subscribe()
        elif action == "resolve":
            # A separate synthetic terminal has handled the request. RC must not answer.
            await self.resolve()
        elif action == "complete":
            assert self.pending is None and not self.posts
            self.running = False
            frame = dict(id=TURN, status="completed", items=[])
            for _ in range(2):
                await self.emit("turn/completed", turn=frame)
            async with asyncio.timeout(3):
                while len(self.arrivals) < 2:
                    await asyncio.sleep(0.02)
                await self.service.queue.join()
            self.check_delivery()
        else:
            self.check_delivery()

    def check_delivery(self):
        s = self.service
        assert self.arrivals == [self.expected, self.expected]
        assert self.deliveries == [self.expected]
        assert all(s.foreground(*d) for d in self.visible)
        assert not s.foreground(*self.background)
        assert self.expected in s.seen
        assert len(self.posts) == 1
        msg = self.posts[0]
        assert set(msg) == {"body", "device_key", "title", "url"}
        assert msg["body"] == "任务已完成" and msg["device_key"] == "background"
        assert msg["title"] == "Codex RC" and msg["url"].startswith(self.origin + "/#notice=")
        link = s.links[msg["url"].split("#notice=", 1)[1]]
        assert link[1][0] == self.background[0] and link[2:] == (self.background[1], self.expected)

    def verify(self, mode):
        assert mode == "python" and not self.running
        self.verify_exchange(self.phases, [])
        assert not self.errors and not self.responses
        print(
            "DELIVERY "
            + json.dumps(
                dict(
                    completed=len(self.arrivals),
                    queued=len(self.deliveries),
                    posts=len(self.posts),
                    foreground=len(self.visible),
                    devices=len(self.visible) + 1,
                    webAnswers=len(self.responses),
                ),
                sort_keys=True,
            ),
            flush=True,
        )


if __name__ == "__main__":
    assert __debug__ and os.geteuid() and os.environ["HOME"] == "/r"
    run_single(Completion, "completion_pair.mjs", __doc__)
