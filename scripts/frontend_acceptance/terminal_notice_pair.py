"""Test opening two local synthetic notification links, never provider delivery."""

import asyncio
from contextlib import asynccontextmanager
import json
import secrets
from time import monotonic, time
from unittest.mock import patch
from codex_rc.server.web import create_app
from runtime_pair import probe
from runtime_pair_targets import Scenario, Target, server
from rust_fixture import login
from terminal_probe import ACTIVE, BrowserTerminal, run_probe


class Notice(BrowserTerminal):
    phases = ("beta", "alpha")
    kind = "persistent"

    @asynccontextmanager
    async def listen(self):
        def linked(config):
            app = create_app(config)
            self.notices = app.state.notifications
            return app

        with patch("terminal_probe.create_app", linked):
            async with super().listen():
                yield self

    def ticket(self, name):
        target = self.scenario.targets[name]
        entry = self.notices.live(target["target"], target["epoch"], ACTIVE)
        owner = entry.owner
        with self.notices.repo.db() as db:
            ids = {
                r[0]
                for r in db.execute(
                    "SELECT device_id FROM web_sessions WHERE user_id=? AND expires_at>?",
                    (owner.user_id, time()),
                )
            }
        (device,) = ids - {self.enrollment_device}
        key = (entry.target, entry.manager.epoch, ACTIVE, "failure", "synthetic")
        ticket = secrets.token_urlsafe(24)
        self.notices.links[ticket] = (monotonic() + 30, (owner.user_id, owner.workspace_id), device, key)
        return dict(**target, ticket=ticket)

    async def inspect(self, reader, writer):
        # Only this fixture's private Unix socket carries these ephemeral test
        # links. No push subscription, delivery, URI logging or public endpoint.
        try:
            step = (await asyncio.wait_for(reader.readline(), 4)).decode().strip()
            if step == "counts":
                result = [(s.count, s.total, len(s.sizes)) for s in self.sinks]
            else:
                self.require(self.phases[len(self.steps) :][:1] == (step,))
                self.steps.append(step)
                result = self.ticket(step)
            writer.write(json.dumps(result).encode("ascii"))
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and set(self.slots) == {1} and not self.ended
        assert not self.sinks[0].count


async def dual(home, binary, narrow, factory, script):
    assert binary is None
    async with factory(home / "alpha").listen() as alpha, Target(home / "beta", "beta").listen() as beta:
        assert alpha.simulation == "persistent"
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in (alpha, beta)))
        pin.chmod(0o600)
        async with server(home, pin, None) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                alpha.enrollment_device = client.headers["X-RC-Device"]
                alpha.scenario = Scenario(client, [alpha, beta])
                await alpha.scenario.enroll()
                await probe("python", port, root / "tls.crt", password, script, narrow=narrow)
                alpha.verify("python")
                assert not beta.responses and not beta.unexpected and beta.loaded == {ACTIVE}
                assert all(command == "/usr/bin/id -u" for command in beta.commands)
                assert {frame.get("method") for frame in beta.frames} <= {
                    "initialize",
                    "initialized",
                    "account/read",
                    "account/rateLimits/read",
                    "thread/loaded/list",
                    "thread/list",
                    "thread/read",
                    "thread/resume",
                    "thread/turns/list",
                    "thread/items/list",
                }
                assert all(q.get("threadId") == ACTIVE for q in beta.calls("thread/resume"))


if __name__ == "__main__":
    with patch("terminal_probe.run", dual):
        run_probe(Notice, "terminal_notice_pair.mjs", __doc__)
