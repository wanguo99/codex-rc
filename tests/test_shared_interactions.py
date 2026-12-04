"""Combined HTTP paths with two simulated clients of the same verified native socket."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
import pwd
from uuid import uuid4
from unittest.mock import AsyncMock, patch

import asyncssh
from fastapi.testclient import TestClient

from codex_rc.central.ownership import SocketInventory, activate_inventory
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.web import create_central_app
from codex_rc.combined import create_combined_app
from codex_rc.sessions import SessionManager, ThreadState
from codex_rc.web import create_app
from test_combined import CENTRAL, HEADERS, ORIGIN, USERNAME, CombinedFixture
from test_central_catalog import FakeWire, T
from test_sessions import metadata


class SharedInteractionTests(CombinedFixture):
    def test_both_modes_race_and_restart_does_not_resend(self):
        user = pwd.getpwuid(os.geteuid()).pw_name
        address = "192.0.2.1"
        key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        with self.repository.db() as db:
            workspace = db.execute("SELECT id FROM workspaces WHERE owner_id=?", (self.owner,)).fetchone()[0]
        activate_inventory(
            self.repository,
            SocketInventory(
                {
                    "hosts": [{"id": "fixture", "endpoints": [address]}],
                    "sockets": [
                        {
                            "id": "common",
                            "host": "fixture",
                            "linux_user": user,
                            "paths": ["/fixture/sock"],
                            "local_socket": str(self.local.socket),
                            "user_id": self.owner,
                            "workspace_id": workspace,
                        }
                    ],
                },
                {(address, 22): key},
            ),
        )
        local_sends = []
        central_sends = []

        def local_app(config, **kwargs):
            self.manager = SessionManager(config.socket)
            self.manager.connected = self.manager.synchronized = True
            self.manager.states[T] = ThreadState(T, metadata(), attached=True)
            self.manager.rpc = AsyncMock()

            async def respond(request_id, body, *, before_send):
                before_send()
                local_sends.append(request_id)

            self.manager.rpc.respond.side_effect = respond
            return create_app(config, self.manager, autostart=False, **kwargs)

        def central_app(*args, **kwargs):
            app = create_central_app(*args, **kwargs)
            self.runtime = app.state.connections
            self.wire = FakeWire(user)
            self.wire.responses = central_sends
            self.runtime.transport_factory = lambda *_: self.wire
            return app

        binding = ApprovedSSHBinding(address, 22, user, "/fixture/sock", key)
        for boot in range(2):
            with (
                patch("codex_rc.combined.create_app", local_app),
                patch("codex_rc.combined.create_central_app", central_app),
            ):
                app = create_combined_app(self.local, self.central, local_owner_id=self.owner)
            with TestClient(app, base_url=ORIGIN, headers=HEADERS) as browser:
                self.assertEqual(
                    browser.post(
                        "/api/v2/auth/login", json={"username": USERNAME, "password": CENTRAL}
                    ).status_code,
                    200,
                )
                if boot == 0:
                    from codex_rc.central.web import COOKIE
                    from codex_rc.central.auth import CentralAuth

                    identity = CentralAuth(self.repository, self.central.session_key).identity(
                        browser.cookies[COOKIE]
                    )
                    registry = self.runtime.registry
                    target = registry.claim(identity, registry.approve(self.owner, "fixture", binding))
                base = "/api/v2/targets/" + target
                self.assertEqual(
                    browser.post(
                        base + "/connect",
                        json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
                    ).status_code,
                    202,
                )

                async def synchronize():
                    async with asyncio.timeout(4):
                        while not self.runtime.active[target].online:
                            await asyncio.sleep(0.01)
                    return self.runtime.active[target].manager

                remote = browser.portal.call(synchronize)
                thread = base + "/threads/" + T
                self.assertEqual(
                    browser.post(
                        thread + "/resume",
                        json={"connectionEpoch": remote.epoch, "operationId": str(uuid4())},
                    ).json()["state"],
                    "confirmed",
                )
                for case in ("local", "central", "race", "uncertain") if boot == 0 else ("uncertain",):

                    async def emit():
                        params = {
                            "threadId": T,
                            "turnId": "fixture-turn",
                            "itemId": case,
                            "command": "fixture",
                            "availableDecisions": ["decline"],
                        }
                        for mgr, rpc_id in ((self.manager, 17), (remote, 42)):
                            mgr.event(
                                {
                                    "id": rpc_id,
                                    "method": "item/commandExecution/requestApproval",
                                    "params": params,
                                },
                                mgr.last_seq + 1,
                            )
                        return [next(iter(mgr.states[T].pending)) for mgr in (self.manager, remote)]

                    local_key, central_key = browser.portal.call(emit)
                    endpoints = [
                        f"/api/v1/threads/{T}/interactions/{local_key}/responses",
                        thread + f"/interactions/{central_key}/responses",
                    ]
                    bodies = [
                        {"operationId": str(uuid4()), "connectionEpoch": mgr.epoch, "choice": "decline"}
                        for mgr in (self.manager, remote)
                    ]

                    def post(i):
                        return browser.post(endpoints[i], json=bodies[i])

                    before = len(local_sends) + len(central_sends)
                    if case == "race":
                        with ThreadPoolExecutor(2) as pool:
                            replies = list(pool.map(post, (0, 1)))
                    else:
                        order = (1, 0) if case == "central" else (0, 1)
                        replies = [post(i) for i in order]
                    wins = [r for r in replies if r.json().get("state") == "awaiting_confirmation"]
                    self.assertEqual(len(wins), 1 if boot == 0 else 0, [r.text for r in replies])
                    self.assertEqual(len(local_sends) + len(central_sends) - before, len(wins))
                    with self.repository.db() as db:
                        claim = db.execute(
                            "SELECT origin,operation_id FROM native_interaction_claims ORDER BY created_at DESC LIMIT 1"
                        ).fetchone()
                        if case in ("local", "central") and boot == 0:
                            self.assertEqual(claim["origin"], case)
                    if case != "uncertain":
                        for mgr, rid in ((self.manager, 17), (remote, 42)):
                            browser.portal.call(
                                mgr.event,
                                {
                                    "method": "serverRequest/resolved",
                                    "params": {"threadId": T, "requestId": rid},
                                },
                                mgr.last_seq + 1,
                            )
        with self.repository.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM native_interaction_claims").fetchone()[0], 4)
