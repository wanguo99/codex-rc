"""Focused independent F contracts. All state is temporary, RPC and SSH are synthetic."""

import asyncio
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase, main
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, WebSocketDisconnect

import catalog_fixture
import test_registry_vault
from test_personal_sync import APPEARANCE, MENU_ORDER, SETTINGS
from test_sessions import T
from codex_rc.server import events, project_files
from codex_rc.server.controls import OperationBody
from codex_rc.server.personal import personal_db


class IndependentCatalog(catalog_fixture.CatalogFixture):
    async def test_F21_108_damaged_menu_preserves_revision_and_raw_data(self):
        path = self.app.state.repository.path
        payload = dict(SETTINGS, sessionMenuOrder=MENU_ORDER)
        saved = await self.a.put(APPEARANCE, json={"revision": 0, "settings": payload})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["revision"], 1)
        for bad in ("[", json.dumps(MENU_ORDER[:-1] + [MENU_ORDER[0]])):
            with personal_db(path) as db:
                before = db.execute("SELECT data FROM appearance").fetchone()[0]
                self.assertEqual(db.execute("UPDATE session_menus SET action_order=?", (bad,)).rowcount, 1)
            self.assertEqual((await self.a.get(APPEARANCE)).status_code, 503)
            update = await self.a.put(
                APPEARANCE, json={"revision": 1, "settings": dict(payload, theme="dark")}
            )
            self.assertEqual(update.status_code, 503)
            with personal_db(path) as db:
                self.assertEqual(db.execute("SELECT data FROM appearance").fetchone()[0], before)
                self.assertEqual(db.execute("SELECT action_order FROM session_menus").fetchone()[0], bad)
        with personal_db(path) as db:
            db.execute("UPDATE session_menus SET action_order=?", (json.dumps(MENU_ORDER),))
        self.assertEqual((await self.a.get(APPEARANCE)).json(), saved.json())

    async def test_F11_002_F11_006_current_blank_thread_only_on_first_page_and_rechecked(self):
        base = f"/api/v2/targets/{self.ids[0]}"
        manager = self.runtime.active[self.ids[0]].manager
        wire = self.wires["alpha"]

        async def create():
            response = await self.a.post(
                base + "/threads",
                json=dict(cwd=wire.cwd, operationId=str(uuid4()), connectionEpoch=manager.epoch),
            )
            self.assertEqual(response.status_code, 200)
            return response.json()

        first = await create()
        self.assertEqual(first["state"], "confirmed")
        ident = first["threadId"]
        self.assertTrue(manager.current_created(ident))
        wire.deleted.add(T)
        path = base + "/directories"
        result = (await self.a.get(path)).json()
        self.assertEqual(result["paths"], [wire.cwd])
        self.assertTrue(result["nextCursor"])
        next_page = (await self.a.get(path, params={"cursor": result["nextCursor"]})).json()
        self.assertEqual(next_page["paths"], [])
        wire.calls.clear()
        second = await create()
        self.assertEqual(second["state"], "confirmed")
        self.assertNotEqual(first["threadId"], second["threadId"])
        lookup = [
            (method, p)
            for method, p in wire.calls
            if method in {"thread/list", "thread/read", "thread/start"}
        ]
        self.assertTrue(
            any(
                m == "thread/list" and p.get("cwd") == wire.cwd and p.get("currentAccountOnly")
                for m, p in lookup
            )
        )
        self.assertIn(("thread/read", {"threadId": ident, "includeTurns": False}), lookup)
        self.assertEqual(sum(m == "thread/start" for m, _ in lookup), 1)

        async def deleted(thread):
            await wire.q.put(json.dumps({"method": "thread/deleted", "params": {"threadId": thread}}))
            async with asyncio.timeout(2):
                while thread not in manager.removed_at:
                    await asyncio.sleep(0.01)
            self.assertFalse(manager.current_created(thread))
            self.assertNotIn(thread, manager.created_here)

        await deleted(second["threadId"])
        for changed in ({"cwd": "/other"}, {"ephemeral": True}, {"status": {"type": "notLoaded"}}):
            wire.calls.clear()
            with patch.dict(wire.created[ident], changed):
                self.assertEqual((await create())["state"], "rejected")
            self.assertNotIn("thread/start", [m for m, _ in wire.calls])
        await deleted(ident)
        self.assertEqual((await self.a.get(path)).json()["paths"], [])
        self.assertEqual((await create())["state"], "rejected")
        wire.deleted.remove(T)
        third = await create()
        self.assertTrue(manager.current_created(third["threadId"]))
        old_epoch = manager.epoch
        wire.deleted.add(T)
        wire.account_id = "other-fixture-account"
        await wire.q.put(json.dumps({"method": "account/updated", "params": {}}))
        async with asyncio.timeout(2):
            while manager.epoch == old_epoch:
                await asyncio.sleep(0.01)
        self.assertFalse(manager.created_here)
        self.assertNotIn(wire.cwd, (await self.a.get(path)).text)
        wire.calls.clear()
        refused = await self.a.post(
            base + "/threads", json=dict(cwd=wire.cwd, operationId=str(uuid4()), connectionEpoch=old_epoch)
        )
        self.assertIn(refused.status_code, {409, 503})
        self.assertNotIn("thread/start", [m for m, _ in wire.calls])

    async def test_F23_022_four_submitting_operations_hold_only_their_target(self):
        alpha, beta = self.ids
        journal = self.app.state.operation_journal
        scope = await self.app.state.operation_executor.scope(self.identity, alpha)
        repo = self.app.state.repository
        bodies = [OperationBody(connectionEpoch=scope.epoch, operationId=uuid4()) for _ in range(4)]
        executors = [self.enterContext(journal.execution()) for _ in bodies]
        with repo.db(write=True) as db:
            for i, body in enumerate(bodies):
                self.assertIsNone(
                    journal.begin(db, self.identity, alpha, str(i), "resume", body, scope, executors[i])
                )
            old = journal.begin(db, self.identity, alpha, "0", "resume", bodies[0], scope, executors[0])
            self.assertEqual(old["state"], "submitting")

        def fields(target):
            return dict(connectionEpoch=self.runtime.active[target].manager.epoch, operationId=str(uuid4()))

        def url(target):
            return f"/api/v2/targets/{target}/threads/{T}/resume"

        fifth = fields(alpha)
        denied = await self.a.post(url(alpha), json=fifth)
        self.assertEqual(denied.status_code, 429)
        self.assertEqual(denied.json()["phase"], "before_dispatch")
        self.assertFalse(any(m == "thread/resume" for m, _ in self.wires["alpha"].calls))
        other = await self.a.post(url(beta), json=fields(beta))
        self.assertEqual(other.json()["state"], "confirmed")
        with repo.db(write=True) as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM central_operations WHERE target_id=? AND state='submitting'",
                    (alpha,),
                ).fetchone()[0],
                4,
            )
            journal.finish(db, alpha, str(bodies[0].operationId), executors[0], "rejected")
        self.assertEqual((await self.a.post(url(alpha), json=fifth)).json()["state"], "confirmed")
        self.assertEqual(sum(m == "thread/resume" for m, _ in self.wires["alpha"].calls), 1)


class IndependentRegistry(TestCase):
    def test_F05_016_approval_and_claim_limits_are_separate(self):
        fixture = test_registry_vault.RegistryVaultTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        user = fixture.alice
        registry = fixture.registry

        def binding(i):
            return replace(fixture.binding, username=f"fixture{i}", socket_path=f"/fixture/{i}.sock")

        approved = [registry.approve(user.user_id, f"lab {i}", binding(i)) for i in range(128)]
        self.assertEqual(len(set(approved)), 128)
        self.assertEqual(registry.approve(user.user_id, "lab 127", binding(127)), approved[-1])
        with self.assertRaisesRegex(ValueError, "Approval capacity"):
            registry.approve(user.user_id, "overflow", binding(128))
        claimed = [registry.claim(user, a) for a in approved]
        self.assertEqual(len(set(claimed)), 128)
        self.assertEqual(registry.claim(user, approved[-1]), claimed[-1])
        registry.revoke(approved[0])
        extra = registry.approve(user.user_id, "released approval", binding(128))
        with self.assertRaisesRegex(ValueError, "Target capacity"):
            registry.claim(user, extra)
        with fixture.repo.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM targets WHERE workspace_id=? AND kind='ssh'", (user.workspace_id,)
                ).fetchone()[0],
                128,
            )
            self.assertIsNone(
                db.execute("SELECT target_id FROM approved_bindings WHERE id=?", (extra,)).fetchone()[0]
            )


class IndependentLimits(IsolatedAsyncioTestCase):
    async def test_F11_029_upload_slots_are_released_on_success_failure_and_cancellation(self):
        app = FastAPI()
        arrived = asyncio.Queue()
        release = asyncio.Event()

        async def inspect(ident):
            arrived.put_nowait(ident)
            await release.wait()
            if ident == "b":
                raise TimeoutError()
            return SimpleNamespace(
                live=True, state=SimpleNamespace(metadata={"cwd": "/project", "status": {"type": "idle"}})
            )

        manager = SimpleNamespace(epoch="epoch", read_scope=inspect, validate_read=Mock())
        transport = SimpleNamespace(open_project_sftp=AsyncMock())
        entry = SimpleNamespace(manager=manager, rpc=SimpleNamespace(transport=transport), windows=False)
        connections = SimpleNamespace(reader=lambda owner, target: entry)
        project_files.install_project_file_routes(
            app, connections, lambda _: SimpleNamespace(device_id="test")
        )
        lifecycle = self.enterContext(patch.object(project_files, "Lifecycle"))
        lifecycle.return_value.find = AsyncMock(return_value={"cwd": "/project"})
        transfer = self.enterContext(patch.object(project_files, "transfer", new_callable=AsyncMock))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://fixture.invalid"
        ) as client:

            async def upload(t):
                return await client.post(
                    f"/api/v2/targets/{t}/threads/{t}/project-files",
                    params={"connectionEpoch": "epoch"},
                    headers={
                        "Content-Type": "application/octet-stream",
                        "X-RC-Device": "test",
                        "X-RC-File-Name": "hello.txt",
                    },
                    content=b"x",
                )

            async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
                active = [tasks.create_task(upload("a"))]
                self.assertEqual(await arrived.get(), "a")
                self.assertEqual((await upload("a")).status_code, 429)
                self.assertTrue(arrived.empty())
                active.extend(tasks.create_task(upload(t)) for t in "bcd")
                self.assertEqual({await arrived.get() for _ in range(3)}, set("bcd"))
                self.assertEqual((await upload("e")).status_code, 429)
                self.assertTrue(arrived.empty())
                active[0].cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await active[0]
                another = tasks.create_task(upload("e"))
                self.assertEqual(await arrived.get(), "e")
                release.set()
            self.assertEqual([t.result().status_code for t in [*active[1:], another]], [503, 201, 201, 201])
            self.assertEqual(transfer.await_count, 3)
            for target in ("a", "b", "c"):
                self.assertEqual((await upload(target)).status_code, 503 if target == "b" else 201)
                self.assertEqual(await arrived.get(), target)
            self.assertEqual(transfer.await_count, 5)

    async def test_F14_002_handshake_device_user_and_global_limits_release_exactly_one(self):
        app = FastAPI()
        app.state.cookie_port = 6202
        origin = "https://fixture.invalid"
        identities = {}
        auth = SimpleNamespace(identity=identities.get, requires_password_change=lambda owner: False)
        notifications = SimpleNamespace(visibility=Mock())
        services = events.install_catalog_events(
            app, SimpleNamespace(active={}), auth, {origin}, None, None, None, notifications
        )
        endpoint = app.routes[-1].endpoint
        release = []
        async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:

            async def open_socket(user, index, admit=True):
                device = f"u{user}-d{index}"
                identities[device] = SimpleNamespace(user_id=user, workspace_id=user, device_id=device)
                ready, close = asyncio.Event(), asyncio.Event()
                status = []

                async def accept(subprotocol):
                    status.append(subprotocol)
                    ready.set()
                    await close.wait()
                    raise WebSocketDisconnect()

                async def reject(code):
                    status.append(code)
                    ready.set()

                ws = SimpleNamespace(
                    app=app,
                    cookies={"__Host-rc-login-6202": device},
                    headers={"origin": origin},
                    scope={"subprotocols": ["codex-rc-v2", "device." + device]},
                    accept=accept,
                    close=reject,
                )
                task = tasks.create_task(endpoint(ws))
                await ready.wait()
                self.assertEqual(status, ["codex-rc-v2" if admit else 1013])
                if admit:
                    release.append((close, task))
                else:
                    await task
                self.assertEqual(sum(services.user_watchers.values()), len(release))

            for user in range(6):
                for device in range(3 if user < 5 else 1):
                    for _ in range(4):
                        await open_socket(user, device)
                    if user == 0 and device == 0:
                        await open_socket(0, 0, False)
                if user == 0:
                    await open_socket(0, 3, False)
            self.assertEqual(services.user_watchers, {0: 12, 1: 12, 2: 12, 3: 12, 4: 12, 5: 4})
            await open_socket(6, 0, False)
            end, task = release.pop(0)
            end.set()
            await task
            self.assertEqual(services.user_watchers[0], 11)
            await open_socket(0, 0)
            await open_socket(6, 0, False)
            for end, _ in release:
                end.set()
        self.assertFalse(services.user_watchers)
        self.assertEqual(notifications.visibility.call_count, 65)


if __name__ == "__main__":
    main()
