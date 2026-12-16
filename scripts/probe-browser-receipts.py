#!/usr/bin/env python3
"""Run built browser clients against a private TLS Central with two in-memory Codex targets.

Run after the frontend build, with PYTHONPATH=backend:tests. No live endpoints, keys or
test-only Web routes. The child uses stdin solely for this fixture's ephemeral login.
"""

import asyncio
import json
import os
import secrets
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

import uvicorn

from central_catalog_fixture import CatalogFixture
from codex_rc.async_questions import AsyncQuestion
from codex_rc.central.config import CentralConfig
from codex_rc.passwords import hash_password
from fixture_tls import certificate
from test_child_approvals import child_request, child_resolved, spawned
from test_directory_tree import DirectoryListing
from test_sessions import OTHER, T

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


class BrowserProbe(CatalogFixture):
    async def asyncSetUp(self):
        # Use the normal server loop settings. Browsers may abandon speculative
        # TLS handshakes before accepting the temporary loopback certificate.
        asyncio.get_running_loop().set_debug(False)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        listener = self.enterContext(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        origin = f"https://127.0.0.1:{port}"
        cert, key = certificate(root)
        self.secret = secrets.token_urlsafe(24)
        self.assertTrue((FRONTEND / "dist/index.html").is_file(), "Build frontend/dist first")
        await self.setup_catalog(
            CentralConfig(
                root / "central.sqlite3",
                os.urandom(32),
                frozenset({origin}),
                cert,
                key,
                FRONTEND / "dist",
                port=port,
            ),
            origin,
            hash_password(self.secret),
        )
        server = uvicorn.Server(
            uvicorn.Config(
                self.app,
                ssl_certfile=cert,
                ssl_keyfile=key,
                access_log=False,
                log_level="error",
                timeout_graceful_shutdown=5,
            )
        )
        serving = asyncio.create_task(server.serve(sockets=[listener]))

        async def shutdown():
            server.should_exit = True
            await asyncio.wait_for(serving, 10)

        self.addAsyncCleanup(shutdown)
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                    self.fail("Test listener did not start")
                await asyncio.sleep(0.02)

    async def test_two_devices_and_lost_creation_receipt(self):
        wire = self.wires["alpha"]
        listing = DirectoryListing(wire.cwd, {wire.cwd: []})
        wire.open_project_sftp = AsyncMock(return_value=listing)
        child = await asyncio.create_subprocess_exec(
            "node",
            "tests/central-receipts.mjs",
            cwd=FRONTEND,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            async with asyncio.timeout(85):
                payload = {"origin": self.origin, "password": self.secret, "target": self.ids[0]}
                child.stdin.write((json.dumps(payload) + "\n").encode())
                await child.stdin.drain()
                self.assertEqual((await child.stdout.readline()).strip(), b"subscribed")
                manager = self.runtime.active[self.ids[0]].manager
                self.assertTrue(manager.states[T].attached)
                self.assertFalse(wire.responses)

                async def item_event(item):
                    await wire.q.put(
                        json.dumps(
                            {
                                "method": "item/completed",
                                "params": {"threadId": T, "turnId": "fixture-turn", "item": item},
                            }
                        )
                    )

                batch = {
                    "type": "agentMessage",
                    "id": "fixture-question",
                    "delivery": "async",
                    "text": "Fixture question",
                    "questions": [
                        {"title": "Choose a colour", "options": ["red", "blue"]},
                        {"title": "Choose a shape", "options": ["square", "circle"]},
                    ],
                }
                await item_event(batch)
                self.assertEqual((await child.stdout.readline()).strip(), b"batch-visible")
                self.assertEqual(len(manager.states[T].public_pending()), 2)

                async def pick(card, answer):
                    text = card.reply_text({card.question["id"]: [answer]})
                    await item_event(
                        {
                            "type": "userMessage",
                            "id": "picked-" + card.key,
                            "content": [{"type": "text", "text": text}],
                        }
                    )

                first, second = AsyncQuestion.cards_from_item(T, batch)
                await pick(second, "circle")
                self.assertEqual((await child.stdout.readline()).strip(), b"question-visible")
                self.assertEqual(len(manager.states[T].public_pending()), 1)
                await item_event(
                    {
                        "type": "userMessage",
                        "id": "terminal-reply",
                        "content": [{"type": "text", "text": "Use green instead"}],
                    }
                )
                self.assertEqual((await child.stdout.readline()).strip(), b"manually-reopened")
                (remaining,) = manager.states[T].public_pending()
                self.assertEqual(remaining["key"], first.key)
                self.assertFalse(wire.responses)
                await pick(first, "blue")
                self.assertEqual((await child.stdout.readline()).strip(), b"question-closed")
                self.assertFalse(manager.states[T].public_pending())
                self.assertFalse(wire.responses)
                await wire.q.put(
                    json.dumps(
                        {
                            "id": 42,
                            "method": "item/commandExecution/requestApproval",
                            "params": {
                                "threadId": T,
                                "availableDecisions": ["accept", "decline"],
                                "command": "echo isolated-test",
                                "cwd": wire.cwd,
                            },
                        }
                    )
                )
                self.assertEqual((await child.stdout.readline()).strip(), b"answered")
                self.assertEqual(wire.responses, [{"id": 42, "result": {"decision": "decline"}}])
                await wire.q.put(
                    json.dumps(
                        {"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}}
                    )
                )
                self.assertEqual((await child.stdout.readline()).strip(), b"root-closed")
                # A newly discovered child was waiting before this client joined.
                wire.relationships[OTHER] = spawned(waiting=True)
                wire.replays[OTHER] = [child_request(number=43, availableDecisions=["accept", "decline"])]
                await wire.q.put(
                    json.dumps({"method": "thread/started", "params": {"thread": wire.relationships[OTHER]}})
                )
                self.assertEqual((await child.stdout.readline()).strip(), b"child-visible")
                self.assertEqual(set(manager.states), {T})
                wire.replays.clear()
                wire.relationships[OTHER] = spawned()
                await wire.q.put(json.dumps(child_resolved(number=43)))
                self.assertEqual((await child.stdout.readline()).strip(), b"child-closed")
                self.assertEqual(len(wire.responses), 1)
                wire.relationships[OTHER] = spawned(waiting=True)
                await wire.q.put(
                    json.dumps(child_request(number=44, availableDecisions=["accept", "decline"]))
                )
                self.assertEqual((await child.stdout.readline()).strip(), b"child-answered")
                self.assertEqual(wire.responses[-1], {"id": 44, "result": {"decision": "decline"}})
                wire.relationships[OTHER] = spawned()
                await wire.q.put(json.dumps(child_resolved(number=44)))
                self.assertEqual((await child.stdout.readline()).strip(), b"reconciled")
                await asyncio.wait_for(self.app.state.announce_update(), 2)
                self.assertEqual(await child.wait(), 0)
                self.assertEqual((await child.stdout.read()).strip(), b"update-notified")
        finally:
            if child.returncode is None:
                child.terminate()
                await child.wait()
        self.assertEqual(len(wire.responses), 2)
        self.assertFalse(self.wires["beta"].responses)
        self.assertEqual([p for name, p in wire.calls if name == "thread/start"], [{"cwd": wire.cwd}])
        self.assertEqual(len(wire.created), 1)
        self.assertEqual(listing.visits, [wire.cwd, wire.cwd])
        self.assertFalse(
            any(
                name.startswith("turn/") or name == "thread/delete"
                for target in self.wires.values()
                for name, _ in target.calls
            )
        )
        with self.app.state.repository.db() as db:
            rows = db.execute(
                "SELECT action,state,thread_id FROM central_operations ORDER BY created_at"
            ).fetchall()
        self.assertEqual(
            [tuple(row) for row in rows],
            [
                ("interaction", "confirmed", T),
                ("interaction", "confirmed", T),
                ("create", "confirmed", next(iter(wire.created))),
            ],
        )
        async with asyncio.timeout(5):
            while self.app.state.central_user_watchers:
                await asyncio.sleep(0.02)


if __name__ == "__main__":
    unittest.main()
