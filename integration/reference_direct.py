"""Finite reference tests run only inside the private, network-isolated lab."""

import asyncio
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, WebSocketDisconnect

from catalog_fixture import CatalogFixture
from test_personal_sync import APPEARANCE, MENU_ORDER, SETTINGS
from test_sessions import T, history_pages, metadata

from codex_rc.__main__ import server_options
from codex_rc.rpc import RpcError
from codex_rc.server import config, events, project_files, web
from codex_rc.server.operation_journal import OperationRefused, OperationScope
from codex_rc.sessions import Conflict, SessionManager, ThreadState
from codex_rc.usage import Usage


class Startup(unittest.TestCase):
    def test_F01_002_default(self):
        expected = Path.home() / ".config/codex-rc/central"
        self.assertEqual(config.state_directory(), expected)
        self.assertFalse(expected.exists())
        with patch.dict(os.environ, CODEX_RC_CENTRAL_DIR="   "), self.assertRaises(ValueError):
            config.state_directory()

    def test_F01_010_nonroot(self):
        config.host.require_unprivileged()
        with patch.object(config.host.os, "geteuid", return_value=0), self.assertRaises(ValueError):
            config.host.require_unprivileged()

    def test_F01_011_private(self):
        with TemporaryDirectory() as folder:
            data = Path(folder) / "data"
            material = data / "session-key"
            original = config.initialize_private_directory(data)
            self.assertEqual(len(original), 32)
            self.assertEqual(config.initialize_private_directory(data), original)
            self.assertEqual(data.stat().st_mode & 0o777, 0o700)
            self.assertEqual(material.stat().st_mode & 0o777, 0o600)
            for path, mode in ((data, 0o750), (material, 0o640)):
                prior = path.stat().st_mode & 0o777
                path.chmod(mode)
                with self.assertRaises(ValueError):
                    config.initialize_private_directory(data)
                path.chmod(prior)
            self.assertEqual(config.initialize_private_directory(data), original)

    def test_F01_052_options(self):
        settings = server_options(Obj(tls_cert="unused", tls_key="unused"))
        self.assertIs(settings["access_log"], False)
        self.assertIs(settings["proxy_headers"], False)
        self.assertEqual(
            [
                settings[k]
                for k in ("limit_concurrency", "backlog", "ws_max_size", "timeout_graceful_shutdown")
            ],
            [128, 128, 128 * 1024, 5],
        )


class DirectReads(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        manager = self.manager = SessionManager(frozenset({T}))
        self.state = manager.states[T] = ThreadState(T, metadata())
        manager.connected = True
        manager.rpc = AsyncMock()

    async def test_F02_003_policy(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        origin = "https://localhost:6202"
        base = config.ServerConfig(root / "central.db", os.urandom(32), frozenset({origin}), root, root, root)
        for public, days in ((False, 30), (True, 10)):
            app = web.create_app(replace(base, public_registration=public, remember_days=days))
            self.addAsyncCleanup(app.state.connections.close)
            async with httpx.AsyncClient(base_url=origin, transport=httpx.ASGITransport(app=app)) as client:
                response = await client.get("/api/v2/auth/session")
                self.assertEqual(response.status_code, 200)
                info = response.json()
                self.assertIs(info["authenticated"], False)
                for key in ("sharedLogin", "accountRecovery", "accountTickets"):
                    self.assertIs(info[key], True)
                self.assertIs(info.get("publicRegistration", False), public)
                self.assertEqual(info.get("rememberDays", 30), days)
                restricted = await client.get("/api/v2/auth/session?capabilities=1")
                self.assertEqual(restricted.json(), {"authenticated": False, "sharedLogin": True})

    async def test_F09_054_retry(self):
        m, s = self.manager, self.state
        m.verified.add(T)
        times = []

        async def refuse(method, params, **kwargs):
            self.assertEqual(method, "thread/resume")
            self.assertEqual(params["threadId"], T)
            kwargs["before_send"]()
            times.append(clock.return_value)
            raise RpcError(-1, "fixture")

        m.rpc.request.side_effect = refuse
        with patch("codex_rc.sessions.monotonic", return_value=20) as clock:
            await m.attach(s, before_send=lambda: None)
            self.assertTrue(s.attach_note)
            self.assertFalse(s.attached)
            self.assertIsNone(s.buffer)
            self.assertEqual(s.attach_retry, 25)
            for tick in (20, 24.99):
                clock.return_value = tick
                await m.attach(s, before_send=lambda: None)
            self.assertEqual(times, [20])
            clock.return_value = 25
            with self.assertRaises(RpcError):
                await m.attach(s, strict=True, before_send=lambda: None)
            self.assertEqual(times, [20, 25])

    async def test_F16_019_tail(self):
        m = self.manager
        self.state.turns["tail"] = dict(id="tail", items=[], status="failed", failureMessage="fixture")
        rows = [
            dict(turnId=ident, item=dict(id=ident, type="agentMessage", text="fixture"))
            for ident in ("recent", "older")
        ]
        m.rpc.call.side_effect = history_pages(self, rows)
        first = await m.history.transcript(T, None, 1)
        self.assertTrue(first["nextCursor"])
        self.assertEqual([t["id"] for t in first["turns"]], ["recent", "tail"])
        self.assertEqual(
            first["turns"][-1],
            dict(id="tail", items=[], status="failed", failureMessage="fixture", hasActivity=False),
        )
        second = await m.history.transcript(T, first["nextCursor"], 1)
        self.assertEqual([t["id"] for t in second["turns"]], ["older"])
        self.assertIsNone(second["nextCursor"])
        rows.insert(0, dict(turnId="tail", item=dict(id="item", type="agentMessage", text="fixture")))
        m.rpc.call.side_effect = history_pages(self, rows)
        included = await m.history.transcript(T, None, 2)
        self.assertEqual([t["id"] for t in included["turns"]].count("tail"), 1)

    def catalog(self, method, pages):
        seen = []
        requests = iter(pages)

        async def read(kind, params):
            if kind == "thread/read":
                self.assertEqual(params, dict(threadId=T, includeTurns=False))
                return {"thread": metadata()}
            self.assertEqual(kind, method)
            self.assertEqual(params["limit"], 100)
            if kind == "model/list":
                self.assertIs(params["includeHidden"], False)
                self.assertEqual(params["modelProvider"], "fixture")
            else:
                self.assertEqual(params["cwd"], metadata()["cwd"])
            seen.append(params.get("cursor"))
            result = next(requests)
            if isinstance(result, Exception):
                raise result
            return result

        self.manager.rpc.call.side_effect = read
        return Usage(self.manager), seen

    async def test_F19_007_projection(self):
        allowed = dict(id="first", model="m", displayName="M", serviceTiers=[], inputModalities=["text"])
        first = [dict(model="hidden", hidden=True), dict(displayName="none"), dict(model=None)]
        usage, seen = self.catalog(
            "model/list",
            [
                dict(data=first, nextCursor="second"),
                dict(data=[dict(allowed, extra=True)]),
            ],
        )
        result = await usage.provider_models("fixture")
        self.assertEqual(seen, [None, "second"])
        self.assertEqual(result, dict(available=True, items=[allowed], provider="fixture"))
        self.assertEqual(await usage.provider_models("fixture"), result)
        self.assertEqual(len(seen), 2)

    async def test_F19_007_empty_name(self):
        usage, _ = self.catalog("model/list", [dict(data=[dict(model="")])])
        self.assertEqual((await usage.provider_models("fixture"))["items"], [])

    async def test_F19_007_limits(self):
        for pages in (
            [dict(data=[], nextCursor="same")] * 2,
            [
                dict(data=[dict(model=str(i * 100 + j)) for j in range(100)], nextCursor=str(i))
                for i in range(5)
            ],
        ):
            usage, seen = self.catalog("model/list", pages)
            with self.assertRaisesRegex(Conflict, "分页异常"):
                await usage.provider_models("fixture")
            self.assertEqual(len(seen), len(pages))
            self.assertFalse(usage.cache)

    async def test_F19_014_limits(self):
        for pages, message in (
            ([RpcError(-32601, "fixture")], "不支持"),
            ([dict(nextCursor="same")] * 2, "分页异常"),
            ([dict(nextCursor=str(i)) for i in range(5)], "超过上限"),
        ):
            usage, seen = self.catalog("permissionProfile/list", pages)
            with self.assertRaisesRegex(Conflict, message):
                await usage.permission_profiles(T)
            self.assertEqual(len(seen), len(pages))

    async def test_F19_014_projection(self):
        pages = [
            dict(data=[dict(id="p", allowed=True, extra=True), {}], nextCursor="two"),
            dict(data=[dict(id="q", allowed=1)]),
        ]
        usage, seen = self.catalog("permissionProfile/list", pages)
        result = await usage.permission_profiles(T)
        self.assertEqual(seen, [None, "two"])
        self.assertEqual(
            result["items"],
            [
                dict(id="p", description=None, allowed=True),
                dict(id="q", description=None, allowed=False),
            ],
        )


class Central(CatalogFixture):
    async def asyncSetUp(self):
        install = web.install_catalog_events
        self.events = Mock()

        def observed(*args, **kwargs):
            actual = install(*args, **kwargs)
            self.events = Mock(wraps=actual.appearance_changed)
            return replace(actual, appearance_changed=self.events)

        with patch.object(web, "install_catalog_events", observed):
            await super().asyncSetUp()

    async def test_F04_003_workspace(self):
        found = []
        for client in (self.a, self.b):
            response = await client.get("/api/v2/workspaces")
            self.assertEqual(response.status_code, 200)
            (row,) = response.json()["items"]
            self.assertEqual(set(row), {"id", "label"})
            found.append(row["id"])
        self.assertEqual(found[0], self.identity.workspace_id)
        self.assertNotEqual(*found)

    async def test_F21_092_mute_difference(self):
        alerts = self.app.state.notifications
        changed = self.enterContext(patch.object(alerts, "mutes_changed", wraps=alerts.mutes_changed))
        path = APPEARANCE
        muted = dict(target=self.ids[0], threadId=T)
        for rev, settings in enumerate(
            (
                dict(sessionMenuOrder=list(reversed(MENU_ORDER))),
                dict(sessionMenuOrder=MENU_ORDER, mutedSessions=[muted]),
                dict(sessionMenuOrder=list(reversed(MENU_ORDER))),
            )
        ):
            result = await self.a.put(path, json=dict(revision=rev, settings=dict(SETTINGS, **settings)))
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["revision"], rev + 1)
            self.assertEqual(self.events.call_count, rev + 1)
            owner, actual = self.events.call_args.args
            self.assertEqual((owner.user_id, actual), (self.identity.user_id, rev + 1))
            if rev:
                changed.assert_called_once()
                self.assertEqual(changed.call_args.args[1], {(self.ids[0], T)})
            else:
                changed.assert_not_called()
            self.assertEqual(result.json()["settings"]["mutedSessions"], [muted] if rev else [])
        self.assertEqual((await self.a.get(path)).json(), result.json())

    async def test_F23_022_inflight(self):
        journal = self.app.state.operation_journal
        first, second = self.ids
        with journal.execution() as executor, journal.repo.db() as db:
            db.execute("BEGIN IMMEDIATE")

            def begin(target, slot):
                epoch = self.runtime.active[target].manager.epoch
                op = str(uuid4())
                scope = OperationScope("fixture", epoch)
                body = Obj(
                    operationId=op,
                    connectionEpoch=epoch,
                    model_dump=lambda **kw: dict(connectionEpoch=epoch, operationId=op),
                )
                result = journal.begin(
                    db, self.identity, target, f"t-{slot}", "resume", body, scope, executor
                )
                self.assertIsNone(result)
                return op

            def count(target):
                return db.execute(
                    "SELECT COUNT(*) FROM central_operations WHERE target_id=? AND state='submitting'",
                    (target,),
                ).fetchone()[0]

            records = [begin(first, slot) for slot in range(4)]
            with self.assertRaises(OperationRefused) as raised:
                begin(first, 4)
            self.assertEqual(raised.exception.reason, "busy")
            self.assertEqual(count(first), 4)
            begin(second, 4)
            self.assertEqual(count(second), 1)
            journal.finish(db, first, records[0], executor, "confirmed")
            self.assertEqual(count(first), 3)
            begin(first, 4)
            self.assertEqual(count(first), 4)
            db.rollback()


class Capacity(unittest.IsolatedAsyncioTestCase):
    async def test_F11_029_uploads(self):
        app = FastAPI()
        ready = asyncio.Queue()
        release = asyncio.Event()
        invoked = []

        async def read(thread):
            invoked.append(thread)
            ready.put_nowait(thread)
            await release.wait()
            # Stop before forwarding any data, exercising the real finally path.
            raise TimeoutError

        open_client = AsyncMock()
        manager = Obj(epoch="e", read_scope=read)
        entry = Obj(manager=manager, rpc=Obj(transport=Obj(open_project_sftp=open_client)))
        project_files.install_project_file_routes(
            app, Obj(reader=lambda *_: entry), lambda _: Obj(device_id="d")
        )
        endpoint = next(route.endpoint for route in app.routes if route.name == "upload_project_file")
        request = Obj(headers={"content-type": "application/octet-stream"})

        async def send(target, expected):
            with self.assertRaises(HTTPException) as exc:
                await endpoint(target, target, request, "e", "fixture", 1, "d")
            self.assertEqual(exc.exception.status_code, expected)

        async with asyncio.timeout(5), asyncio.TaskGroup() as group:
            for name in "abcd":
                group.create_task(send(name, 503))
                self.assertEqual(await ready.get(), name)
                if name == "a":
                    await send(name, 429)
            await send("e", 429)
            self.assertEqual(invoked, list("abcd"))
            release.set()
        await send("a", 503)
        await send("e", 503)
        self.assertEqual(invoked, list("abcdae"))
        open_client.assert_not_awaited()

    async def test_F14_002_event_slots(self):
        app = FastAPI()
        notifications = Mock()
        origin = "https://localhost:6202"
        auth = Obj(identity=lambda user: user, requires_password_change=lambda _: False)
        service = events.install_catalog_events(app, Obj(), auth, {origin}, None, None, None, notifications)
        endpoint = next(route.endpoint for route in app.routes if route.name == "events")
        # Stop immediately at WS accept, with the service's own registration still installed.
        self.enterContext(patch("codex_rc.server.browser_login.session_token", lambda ws: ws.owner))

        async def idle(_feed):
            await asyncio.Future()

        self.enterContext(patch.object(events.OwnerEvents, "run", idle))
        leases = {}

        async def occupy(user, device, accepted=True):
            owner = Obj(user_id=user, workspace_id=user, device_id=device)
            arrived = asyncio.Event()
            leave = asyncio.Event()
            status = []

            async def close(*, code):
                status.append(code)
                arrived.set()

            async def accept(*, subprotocol):
                status.append(subprotocol)
                arrived.set()
                await leave.wait()
                raise WebSocketDisconnect()

            ws = Obj(
                owner=owner,
                headers={"origin": origin},
                scope={"subprotocols": ["codex-rc-v2", "device." + device]},
                close=close,
                accept=accept,
            )
            task = group.create_task(endpoint(ws))
            await arrived.wait()
            self.assertEqual(status, ["codex-rc-v2"] if accepted else [1013])
            if accepted:
                leases[task] = leave
            else:
                await task
            self.assertEqual(sum(service.user_watchers.values()), len(leases))
            return task

        async def remove(task):
            leases.pop(task).set()
            await task
            self.assertEqual(sum(service.user_watchers.values()), len(leases))

        async with asyncio.timeout(10), asyncio.TaskGroup() as group:
            for name in "abc":
                for _ in range(4):
                    await occupy("owner", name)
                if name == "a":
                    await occupy("owner", name, False)
            await occupy("owner", "d", False)
            await remove(next(iter(leases)))
            await occupy("owner", "a")
            for n in range(52):
                await occupy(f"user-{n}", f"device-{n}")
            self.assertEqual(len(leases), 64)
            await occupy("next", "next", False)
            await remove(next(iter(leases)))
            await occupy("next", "next")
            for task in list(leases):
                await remove(task)
        self.assertFalse(service.user_watchers)
        self.assertEqual(notifications.visibility.call_count, 66)


if __name__ == "__main__":
    if Path.home() != Path("/r") or os.geteuid() == 0 or not __debug__:
        raise SystemExit("Run reference_lab.py inside its private sandbox")
    suite = unittest.defaultTestLoader.loadTestsFromModule(__import__("__main__"))
    names = [test.id() for tests in suite for test in tests]
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    assert result.testsRun == len(set(names)) == len(names)
    assert not (result.skipped or result.unexpectedSuccesses or result.expectedFailures)
    status = dict.fromkeys(names, "ok")
    for category, rows in (("failure", result.failures), ("error", result.errors)):
        for test, _ in rows:
            assert status[test.id()] == "ok"
            status[test.id()] = category
    print("DIRECT " + json.dumps(status, sort_keys=True))
    raise SystemExit(int(not result.wasSuccessful()))
