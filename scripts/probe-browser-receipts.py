#!/usr/bin/env python3
"""Run built browser clients against a private TLS server with two in-memory Codex targets.

Run after the frontend build, with PYTHONPATH=backend:tests. No live endpoints, keys or
test-only Web routes. The parent uses stdin for ephemeral login and test synchronization.
"""

import asyncio
import json
import os
import secrets
import socket
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import uvicorn

from catalog_fixture import CatalogFixture
from codex_rc.async_questions import AsyncQuestion
from codex_rc.server.config import ServerConfig
from codex_rc.passwords import hash_password
from fixture_tls import certificate
from plan_fixture import install_plan_wire, native_goal
from test_child_approvals import child_request, child_resolved, spawned
from test_directory_tree import DirectoryListing
from test_sessions import OTHER, T

WEB = os.environ.get("RC_TEST_FRONTEND", "frontend")
if WEB not in ("frontend", "rust-frontend"):
    raise ValueError("Unexpected frontend directory")
FRONTEND = Path(__file__).resolve().parents[1] / WEB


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
        self.assertTrue((FRONTEND / "dist/index.html").is_file(), f"Build {FRONTEND.name}/dist first")
        await self.setup_catalog(
            ServerConfig(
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

    @asynccontextmanager
    async def browsers(self, scenario):
        child = await asyncio.create_subprocess_exec(
            "node",
            "tests/browser-receipts.mjs",
            cwd=FRONTEND,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            payload = {
                "origin": self.origin,
                "password": self.secret,
                "target": self.ids[0],
                "otherTarget": self.ids[1],
                "thread": T,
                "scenario": scenario,
            }
            child.stdin.write((json.dumps(payload) + "\n").encode())
            await child.stdin.drain()
            yield child
        finally:
            if child.returncode is None:
                child.terminate()
                await child.wait()

    async def test_session_menu_between_mobile_and_desktop(self):
        async with self.browsers("menu-sync") as child, asyncio.timeout(65):
            self.assertEqual(await child.wait(), 0)
        # Customizing shortcuts (even for delete) never dispatches a native action.
        self.assertFalse(
            any(
                method.startswith("turn/")
                or method in ("thread/delete", "thread/name/set", "thread/goal/set", "thread/settings/update")
                for transport in self.wires.values()
                for method, _ in transport.calls
            )
        )
        with self.app.state.repository.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_operations").fetchone()[0], 0)

    async def test_session_order_between_mobile_and_desktop(self):
        async with self.browsers("order-sync") as child, asyncio.timeout(65):
            self.assertEqual(await child.stdout.readline(), b"order-ready\n")
            # Initial subscriptions are complete. Sorting must not resume a thread.
            for wire in self.wires.values():
                wire.calls.clear()
            child.stdin.write(b"order-start\n")
            await child.stdin.drain()
            self.assertEqual(await child.wait(), 0)
        for wire in self.wires.values():
            self.assertFalse(wire.responses)
            self.assertFalse(
                [
                    method
                    for method, _ in wire.calls
                    if method.startswith("turn/")
                    or method
                    in (
                        "thread/resume",
                        "thread/start",
                        "thread/archive",
                        "thread/unarchive",
                        "thread/delete",
                        "thread/name/set",
                        "thread/goal/set",
                        "thread/goal/clear",
                        "thread/settings/update",
                    )
                ]
            )
        with self.app.state.repository.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_operations").fetchone()[0], 0)
            rows = db.execute("SELECT target_id, revision, data FROM central_preferences").fetchall()
        self.assertEqual(
            {target: (rev, json.loads(data)["manualRanks"]) for target, rev, data in rows},
            {target: (2, {T: rank}) for rank, target in enumerate(self.ids)},
        )

    async def test_goal_usage_and_idle_edit_between_mobile_and_desktop(self):
        wire = self.wires["alpha"]
        wire.queue_items = []
        wire.goal = native_goal(objective="Original")

        async def notify(**updates):
            await wire.q.put(
                json.dumps(
                    {
                        "method": "thread/goal/updated",
                        "params": {"threadId": T, "goal": {**wire.goal, **updates}},
                    }
                )
            )

        async with self.browsers("goal-sync") as child, asyncio.timeout(65):
            self.assertEqual(await child.stdout.readline(), b"goal-ready\n")
            # The native read still reports zero for this same-second update.
            await notify(tokensUsed=955, timeUsedSeconds=12)
            self.assertEqual(await child.stdout.readline(), b"goal-edited\n")
            self.assertEqual(wire.goal["objective"], "Revised")
            await notify(tokensUsed=973, timeUsedSeconds=15)
            self.assertEqual(await child.wait(), 0)
        self.assertEqual(
            [
                (method, params)
                for transport in self.wires.values()
                for method, params in transport.calls
                if method.startswith("turn/") or method in ("thread/goal/set", "thread/goal/clear")
            ],
            [("thread/goal/set", {"threadId": T, "origin": "user", "objective": "Revised"})],
        )

    async def test_plan_mode_between_mobile_and_desktop(self):
        wire = self.wires["alpha"]
        native = install_plan_wire(self, wire)
        async with self.browsers("plan-sync") as child, asyncio.timeout(55):
            self.assertEqual(await child.wait(), 0)
        self.assertEqual(native.mode, "default")
        self.assertEqual(
            [
                (name, params["threadId"], params["collaborationMode"]["mode"])
                for name, transport in self.wires.items()
                for method, params in transport.calls
                if method == "thread/settings/update"
            ],
            [("alpha", T, "plan"), ("alpha", T, "default")],
        )
        self.assertFalse(
            any(
                method.startswith("turn/") or method == "thread/goal/set"
                for transport in self.wires.values()
                for method, _ in transport.calls
            )
        )
        with self.app.state.repository.db() as db:
            rows = db.execute("SELECT actor_device, state FROM central_operations").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({row[0] for row in rows}), 2)
        self.assertEqual({row[1] for row in rows}, {"confirmed"})

    async def test_peer_finishes_turn_after_preflight_before_dispatch(self):
        wire = self.wires["alpha"]
        manager = self.runtime.active[self.ids[0]].manager

        def receipts():
            with self.app.state.repository.db() as db:
                rows = db.execute(
                    "SELECT operation_id, state, actor_device, target_id, thread_id, action FROM central_operations"
                ).fetchall()
            for row in rows:
                self.assertEqual(tuple(row)[3:], (self.ids[0], T, "message"))
            return {row[0]: (row[1], row[2]) for row in rows}

        def assert_starts(*ids):
            self.assertEqual(
                [
                    (target, name, params.get("threadId"), params.get("clientUserMessageId"))
                    for target, transport in self.wires.items()
                    for name, params in transport.calls
                    if name.startswith("turn/") or name in ("thread/start", "thread/delete")
                ],
                [("alpha", "turn/start", T, operation_id) for operation_id in ids],
            )

        async with self.browsers("send-race") as child, asyncio.timeout(55):
            # Browser A holds the real outbound POST after its last control GET.
            # Only B may reach the server until its synthetic native turn ends.
            event = json.loads(await child.stdout.readline())
            self.assertEqual(event["stage"], "peer-started")
            peer, stale = event["peer"], event["stale"]
            self.assertNotEqual(peer, stale)
            assert_starts(peer)
            first = receipts()
            self.assertEqual(set(first), {peer})
            self.assertEqual(first[peer][0], "confirmed")
            turn = wire.active_turn
            self.assertTrue(turn)
            self.assertEqual(manager.require(T).active_turn, turn)
            wire.active_turn = None
            for method, fields in [
                ("turn/completed", {"turn": {"id": turn, "status": "completed", "items": []}}),
                ("thread/status/changed", {"status": {"type": "idle"}}),
            ]:
                await wire.q.put(json.dumps({"method": method, "params": {"threadId": T, **fields}}))
            async with asyncio.timeout(5):
                while manager.require(T).active_turn or manager.require(T).facts().status != "idle":
                    await asyncio.sleep(0.01)
            self.assertEqual(manager.require(T).turns[turn]["status"], "completed")
            child.stdin.write(b"peer-idle\n")
            await child.stdin.drain()
            self.assertEqual((await child.stdout.readline()).strip(), b"stale-rejected")
            assert_starts(peer)
            after = receipts()
            self.assertEqual(set(after), {peer, stale})
            self.assertEqual(after[peer], first[peer])
            self.assertEqual(after[stale][0], "rejected")
            self.assertNotEqual(after[stale][1], after[peer][1])
            child.stdin.write(b"allow-retry\n")
            await child.stdin.drain()
            retry = json.loads(await child.stdout.readline())["retry"]
            self.assertEqual(await child.wait(), 0)
            self.assertNotIn(retry, after)
            assert_starts(peer, retry)
            self.assertEqual(receipts(), {**after, retry: ("confirmed", after[stale][1])})

    async def test_two_devices_and_lost_creation_receipt(self):
        wire = self.wires["alpha"]
        listing = DirectoryListing(wire.cwd, {wire.cwd: []})
        wire.open_project_sftp = AsyncMock(return_value=listing)
        async with self.browsers("receipts") as child:
            async with asyncio.timeout(85):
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
                self.assertEqual((await child.stdout.readline()).strip(), b"dismiss-ready")
                await item_event({**batch, "id": "fixture-dismiss"})
                self.assertEqual((await child.stdout.readline()).strip(), b"dismissed")
                self.assertFalse(manager.states[T].public_pending())
                self.assertEqual(len(wire.responses), 2)
                self.assertEqual((await child.stdout.readline()).strip(), b"reconciled")
                await asyncio.wait_for(self.app.state.announce_update(), 2)
                self.assertEqual(await child.wait(), 0)
                self.assertEqual((await child.stdout.read()).strip(), b"update-notified")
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
                ("interaction", "confirmed", T),
                ("interaction", "confirmed", T),
                ("create", "confirmed", next(iter(wire.created))),
            ],
        )
        async with asyncio.timeout(5):
            while self.app.state.user_watchers:
                await asyncio.sleep(0.02)


if __name__ == "__main__":
    unittest.main()
