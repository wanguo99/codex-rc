"""Codex RC catalog integration regressions using an isolated synthetic App Server fixture."""

import asyncio
from time import time
from uuid import uuid4
from unittest.mock import patch

import httpx
from browser_client import AsyncBrowserClient

from browser_client import COOKIE
from codex_rc.domain import ThreadState
from codex_rc.rpc import RpcError
from codex_rc.server.history_channel import HistoryIdentityUnavailable
from codex_rc.session_scan import InvalidNativeResponse
from codex_rc.transport import TransportFailure
from test_sessions import T, metadata


from catalog_fixture import CatalogFixture


class CatalogTests(CatalogFixture):
    async def test_limits_disabled_in_flight_takes_priority_over_transport_loss(self):
        await self.check_limits_disabled_in_flight(disconnected=True)

    async def test_limits_disabled_in_flight_drops_successful_result(self):
        await self.check_limits_disabled_in_flight(disconnected=False)

    async def check_limits_disabled_in_flight(self, *, disconnected):
        target = self.ids[0]
        entry = self.runtime.active[target]
        path = f"/api/v2/targets/{target}/limits"
        original = entry.rpc.call
        calls = 0
        repo = self.app.state.repository
        repo.create_user("fixture-admin", "hash", self.identity, role="admin")

        async def limits(method, *args, **kwargs):
            nonlocal calls
            if method == "account/rateLimits/read":
                calls += 1
                repo.set_enabled(self.identity.user_id, False)
                if disconnected:
                    raise ConnectionError("link closed")
            return await original(method, *args, **kwargs)

        entry.usage.cache.clear()
        with patch.object(entry.rpc, "call", limits):
            for _ in range(2):
                response = await self.a.get(path)
                self.assertEqual(response.status_code, 401, response.text)
                self.assertNotIn("items", response.json())
        self.assertEqual(calls, 1)
        self.assertFalse(self.app.state.read_budget.targets)

    async def test_limits_transport_failure_with_active_login_is_unavailable(self):
        target = self.ids[0]
        with patch.object(self.runtime.active[target].usage, "limits", side_effect=ConnectionError()):
            response = await self.a.get(f"/api/v2/targets/{target}/limits")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("items", response.json())

    async def test_history_failures_have_distinct_safe_diagnostics(self):
        target = self.ids[0]
        manager = self.runtime.active[target].manager
        path = f"/api/v2/targets/{target}/threads/{T}/transcript"
        for failure, reason, detail in (
            (TimeoutError("private"), "timeout", "历史消息读取超时"),
            (ConnectionError("private"), "transport", "历史消息读取连接暂时不可用"),
            (HistoryIdentityUnavailable("private"), "history_identity", "历史消息读取时未能核实 Codex 账号"),
            (
                TransportFailure("ssh_socket_unavailable"),
                "ssh_socket_unavailable",
                "无法打开 Codex 控制套接字",
            ),
            (
                TransportFailure("ssh_windows_proxy_unavailable"),
                "ssh_windows_proxy_unavailable",
                "无法打开 Codex 代理",
            ),
            (TransportFailure("codex_handshake"), "codex_handshake", "与 Codex 握手未完成"),
            (TransportFailure("history_channel_busy"), "history_channel_busy", "通道仍在释放"),
            (InvalidNativeResponse("private"), "invalid_response", "历史消息返回格式异常"),
            (
                RpcError(-32601, "private", reason="items_list_unavailable"),
                "items_list_unavailable",
                "暂不支持按条分页读取",
            ),
            (RpcError(-32000, "private"), "rpc", "历史消息暂时无法从 Codex 获取"),
        ):
            with self.assertLogs("codex_rc.server.budget", "WARNING") as logs:
                with patch.object(manager.history, "transcript", side_effect=failure):
                    result = await self.a.get(path)
            (record,) = logs.output
            self.assertIn("view=transcript status=503", record)
            self.assertIn(f"reason={reason}", record)
            self.assertIn(result.json()["requestId"], record)
            self.assertNotIn(target, record)
            self.assertNotIn("private", record)
            self.assertNotIn("private", result.text)
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.json()["code"], "TARGET_READ_UNAVAILABLE")
            self.assertIn(detail, result.json()["detail"])
        self.assertEqual((await self.a.get(path)).status_code, 200)

    async def test_history_diagnostics_sample_the_first_retry_and_bound_repeated_failures(self):
        target = self.ids[0]
        manager = self.runtime.active[target].manager
        path = f"/api/v2/targets/{target}/threads/{T}/transcript"
        with (
            self.assertLogs("codex_rc.server.budget", "WARNING") as logs,
            patch.object(manager.history, "transcript", side_effect=TransportFailure("private")),
            patch("codex_rc.server.budget.monotonic", side_effect=[0, 1, 2, 3, 30]),
        ):
            results = [await self.a.get(path) for _ in range(5)]
        self.assertTrue(all(result.status_code == 503 for result in results))
        self.assertEqual(len(logs.output), 3)
        for record, index in zip(logs.output, (0, 1, 4), strict=True):
            self.assertIn(results[index].json()["requestId"], record)
            self.assertIn("reason=transport", record)
            self.assertNotIn("private", record)
            self.assertNotIn("private", results[index].text)
        self.assertIn("suppressed=2", logs.output[-1])

    async def test_diagnostics_are_owned_and_release_read_budget(self):
        owner = await self.a.get("/api/v2/diagnostics")
        self.assertEqual(owner.status_code, 200)
        data = owner.json()
        self.assertEqual({t["targetId"] for t in data["targets"]}, set(self.ids))
        self.assertEqual(data["activeConnections"], 2)
        self.assertEqual(data["inFlightReads"], 0)
        self.assertEqual((await self.b.get("/api/v2/diagnostics")).json()["targets"], [])
        self.assertEqual(
            (await self.a.get("/api/v2/diagnostics", headers={"X-RC-Device": "foreign"})).status_code, 401
        )
        self.assertNotIn("hostname", owner.text)
        self.assertNotIn("socketPath", owner.text)

    async def test_concurrent_devices_share_only_the_inflight_catalog_and_cancel_independently(self):
        target = self.ids[0]
        path = f"/api/v2/targets/{target}/threads"
        token = "second-fixture-device"
        self.app.state.repository.issue(
            self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600
        )
        wire = self.wires["alpha"]
        wire.calls.clear()
        wire.pause_catalog = asyncio.Event()
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        ) as other_device:
            first = asyncio.create_task(self.a.get(path))
            second = asyncio.create_task(other_device.get(path))
            try:
                async with asyncio.timeout(2):
                    while self.app.state.read_budget.targets.get(target) != 2 or not wire.calls:
                        await asyncio.sleep(0)
                self.assertEqual((await self.b.get(path)).status_code, 404)
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                self.assertEqual(self.app.state.read_budget.targets[target], 1)
            finally:
                wire.pause_catalog.set()
                await asyncio.gather(first, second, return_exceptions=True)
            self.assertEqual(second.result().json()["threads"][0]["title"], "alpha")
            self.assertEqual(sum(method == "thread/list" for method, _ in wire.calls), 1)
            self.assertEqual((await self.a.get(path)).status_code, 200)
            self.assertEqual(sum(method == "thread/list" for method, _ in wire.calls), 2)
            self.assertFalse(self.app.state.read_budget.targets)
            wire.pause_catalog.clear()
            first = asyncio.create_task(self.a.get(path))
            second = asyncio.create_task(other_device.get(path))
            try:
                async with asyncio.timeout(2):
                    while self.app.state.read_budget.targets.get(target) != 2:
                        await asyncio.sleep(0)
                device = self.app.state.auth.identity(token)
                self.app.state.repository.revoke(device.user_id, device.device_id)
            finally:
                wire.pause_catalog.set()
                await asyncio.gather(first, second, return_exceptions=True)
            self.assertEqual(first.result().status_code, 200)
            self.assertEqual(second.result().status_code, 403)
            self.assertNotIn("alpha", second.result().text)
            self.assertEqual(sum(method == "thread/list" for method, _ in wire.calls), 3)
            self.assertFalse(self.app.state.read_budget.targets)

    async def test_active_projection_precedes_history_and_bounded_page_scopes_limit(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        wire = self.wires["alpha"]
        manager = self.runtime.active[target].manager
        await manager.scan()
        wire.calls.clear()
        active = await self.a.get(base + "/active-threads")
        self.assertEqual(active.status_code, 200)
        self.assertEqual(active.json()["loadedIds"], [T])
        self.assertEqual(active.json()["threads"][0]["title"], "alpha")
        self.assertIsNone(active.json()["nextCursor"])
        self.assertEqual(wire.calls, [])
        self.assertEqual((await self.b.get(base + "/active-threads")).status_code, 404)
        self.assertEqual(
            (await self.a.get(base + "/active-threads", headers={"X-RC-Device": "foreign"})).status_code,
            401,
        )
        history = await self.a.get(base + "/threads")
        self.assertEqual(history.status_code, 200)
        native = next(params for method, params in wire.calls if method == "thread/list")
        self.assertEqual(native["limit"], 30)
        self.assertTrue(native["currentAccountOnly"])
        cursor = history.json()["nextCursor"]
        self.assertEqual(
            (await self.a.get(base + "/threads", params={"cursor": cursor, "limit": 20})).status_code, 409
        )
        self.assertEqual((await self.a.get(base + "/threads", params={"limit": 101})).status_code, 422)
        self.assertFalse(any(method == "thread/resume" for method, _ in wire.calls))
        manager = self.runtime.active[target].manager
        manager.verified.discard(T)
        self.assertEqual((await self.a.get(base + "/active-threads")).json()["threads"], [])

    async def test_first_page_adds_only_owned_cold_pins_without_loading_them(self):
        alpha, beta = self.ids
        base = f"/api/v2/targets/{alpha}"
        path = base + "/threads"
        cold = "cold-pin"
        for server in self.wires.values():
            # Off the native first page, but discoverable by includedThreadIds on both targets.
            server.relationships[cold] = metadata(cold, {"type": "notLoaded"})
            server.unloaded.add(cold)
        original = (await self.a.get(path)).json()
        self.assertEqual([row["id"] for row in original["threads"]], [T])
        prefs = (await self.a.get(base + "/preferences")).json()
        saved = await self.a.patch(
            base + "/preferences",
            json={
                "connectionEpoch": prefs["epoch"],
                "scope": prefs["scope"],
                "revision": prefs["revision"],
                "data": {"pins": [T, cold]},
            },
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        wire = self.wires["alpha"]
        wire.calls.clear()
        self.assertEqual((await self.b.get(path)).status_code, 404)
        self.assertEqual(wire.calls, [])
        page = (await self.a.get(path)).json()
        self.assertCountEqual([row["id"] for row in page["threads"]], [T, cold])
        self.assertEqual(page["loadedIds"], [T])
        self.assertEqual(page["nextCursor"], original["nextCursor"])
        self.assertTrue(page["nextCursor"])
        entry = self.runtime.active[alpha]
        self.assertNotIn(cold, entry.manager.states)
        extra = [p for m, p in wire.calls if m == "thread/list" and "includedThreadIds" in p]
        self.assertEqual([p["includedThreadIds"] for p in extra], [[cold]])
        self.assertTrue(extra[0]["currentAccountOnly"] and extra[0]["useStateDbOnly"])
        self.assertFalse(extra[0]["archived"])
        self.assertFalse(any(m == "thread/resume" or p.get("threadId") == cold for m, p in wire.calls))

        # Another client has now loaded the same off-page pin. Reuse the
        # verified projection without a second per-thread read.
        wire.unloaded.remove(cold)
        entry.manager.states[cold] = ThreadState(cold, metadata(cold), attached=True)
        entry.manager.verified.add(cold)
        wire.calls.clear()
        active = (await self.a.get(path)).json()
        self.assertCountEqual(active["loadedIds"], [T, cold])
        self.assertTrue(next(row for row in active["threads"] if row["id"] == cold)["attached"])
        self.assertFalse(any(p.get("threadId") == cold for _, p in wire.calls))
        wire.unloaded.add(cold)
        entry.manager.verified.discard(cold)
        entry.manager.states.pop(cold)

        wire.calls.clear()
        for params in ({"cursor": page["nextCursor"]}, {"search": "alpha"}, {"archived": True}):
            result = await self.a.get(path, params=params)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertNotIn(cold, [row["id"] for row in result.json()["threads"]])
        self.assertFalse(any("includedThreadIds" in p for _, p in wire.calls))
        peer = (await self.a.get(f"/api/v2/targets/{beta}/threads")).json()
        self.assertEqual([row["id"] for row in peer["threads"]], [T])
        entry.manager.allowlist = frozenset({T})
        restricted = (await self.a.get(path)).json()
        self.assertEqual([row["id"] for row in restricted["threads"]], [T])
        self.assertFalse(any(cold in p.get("includedThreadIds", []) for _, p in wire.calls))
        entry.manager.allowlist = frozenset()
        wire.account_id = "another-account"
        entry.usage.cache.clear()
        self.assertEqual((await self.a.get(path)).status_code, 409)
        self.assertFalse(entry.manager.connected)
        await self.reconnect_account(alpha, "another-account")
        changed = (await self.a.get(path)).json()
        self.assertEqual([row["id"] for row in changed["threads"]], [T])

    async def test_message_time_reads_cold_history_without_attachment_and_is_owner_scoped(self):
        target = self.ids[0]
        manager = self.runtime.active[target].manager
        wire = self.wires["alpha"]
        wire.unloaded.add(T)
        manager.states.pop(T, None)
        manager.verified.discard(T)
        wire.calls.clear()
        path = f"/api/v2/targets/{target}/threads/{T}/message-time"
        response = await self.a.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "targetId": target,
                "threadId": T,
                "epoch": manager.epoch,
                "lastMessageAt": 1.0,
                "lastInputAt": None,
            },
        )
        self.assertEqual(
            [method for method, _ in wire.calls], ["thread/list", "thread/items/list", "thread/items/list"]
        )
        self.assertEqual(wire.calls[2][1]["cursor"], "search-fixture-cursor")
        self.assertTrue(wire.calls[0][1]["currentAccountOnly"])
        self.assertEqual(wire.calls[0][1]["includedThreadIds"], [T])
        self.assertEqual(wire.calls[1][1]["limit"], 4)
        self.assertIs(wire.calls[1][1]["deferImages"], True)
        self.assertNotIn(T, manager.states)
        self.assertIn(T, wire.unloaded)
        count = len(wire.calls)
        self.assertEqual((await self.b.get(path)).status_code, 404)
        self.assertEqual((await self.a.get(path, headers={"X-RC-Device": "foreign"})).status_code, 401)
        self.assertEqual(len(wire.calls), count)
        self.assertEqual((await self.a.get(path.replace(T, "unknown-thread"))).status_code, 404)
        wire.archived.add(T)
        self.assertEqual((await self.a.get(path)).status_code, 404)
        archived = await self.a.get(path, params={"archived": "true"})
        self.assertEqual(archived.status_code, 200)
        self.assertEqual(archived.json()["lastMessageAt"], 1.0)
        self.assertFalse(any(method == "thread/resume" for method, _ in wire.calls))
        self.assertFalse(self.app.state.read_budget.targets)

    async def test_aggregate_same_thread_ids_scoped_cursors_and_history(self):
        paths = ["/api/v2/targets/" + t for t in self.ids]
        result = await self.a.get("/api/v2/threads")
        self.assertEqual(result.status_code, 200)
        rows = result.json()["items"]
        self.assertEqual({g["page"]["threads"][0]["title"] for g in rows}, {"alpha", "beta"})
        self.assertTrue(all(g["page"]["loadedIds"] == [T] for g in rows))
        self.assertEqual((await self.b.get("/api/v2/threads")).json()["items"], [])
        self.assertEqual(
            (await self.a.get("/api/v2/threads", headers={"X-RC-Device": "other-device"})).status_code, 401
        )
        page = (await self.a.get(paths[0] + "/threads")).json()
        cursor = page["nextCursor"]
        self.assertEqual(
            (await self.a.get(paths[0] + "/threads", params={"cursor": cursor})).status_code, 200
        )
        for url, params in (
            (paths[1] + "/threads", {"cursor": cursor}),
            (paths[0] + "/threads", {"cursor": cursor, "search": "other"}),
            (paths[0] + f"/threads/{T}/transcript", {"cursor": cursor}),
        ):
            self.assertEqual((await self.a.get(url, params=params)).status_code, 409)
        self.assertEqual(
            (
                await self.a.get(paths[0] + "/threads", params={"archived": "true", "cursor": cursor})
            ).status_code,
            409,
        )
        archive = (await self.a.get(paths[0] + "/threads", params={"archived": "true"})).json()
        self.assertEqual(archive["loadedIds"], [])
        for path, name in zip(paths, ("alpha", "beta")):
            url = path + f"/threads/{T}/transcript"
            self.assertEqual((await self.b.get(url)).status_code, 404)
            turn = (await self.a.get(url)).json()["turns"][0]
            self.assertEqual(turn["items"][0]["text"], name)
            self.assertEqual(turn["durationMs"], 330000)
            self.assertEqual(turn["completedAt"], 1330)
            self.assertEqual((await self.a.get(path + "/threads/foreign/transcript")).status_code, 404)
            for _ in range(2):
                self.assertEqual((await self.a.get(path + "/limits")).status_code, 200)
            self.assertEqual(sum(m == "account/rateLimits/read" for m, _ in self.wires[name].calls), 1)
            self.assertFalse(any(m == "thread/resume" for m, _ in self.wires[name].calls))

    async def test_model_directories_filter_invalid_ids_preserve_order_and_reject_cycles(self):
        target = self.ids[0]
        entry = self.runtime.active[target]
        base = f"/api/v2/targets/{target}"
        original = entry.rpc.call
        requests = []

        async def catalog(method, params, **kwargs):
            if method != "model/list":
                return await original(method, params, **kwargs)
            self.assertIs(params["includeHidden"], False)
            requests.append(params.get("cursor"))
            if cycle:
                return {"data": [], "nextCursor": "same"}
            if params.get("cursor"):
                return {"data": [{"model": "last", "displayName": "Last"}, {"model": "unnamed"}]}
            return {
                "data": [
                    {"model": None},
                    {"model": ""},
                    {"model": " \t "},
                    {"displayName": "missing"},
                    {"model": "hidden", "hidden": True},
                    {"model": "first", "displayName": "   "},
                    {"model": "second", "displayName": ""},
                ],
                "nextCursor": "next",
            }

        with patch.object(entry.rpc, "call", catalog):
            for path, params in (
                (base + "/models", {"epoch": entry.manager.epoch}),
                (base + f"/threads/{T}/models", {"archived": True}),
            ):
                self.wires["alpha"].archived.add(T)
                for cycle in (False, True):
                    with self.subTest(path=path, cycle=cycle):
                        entry.usage.cache.clear()
                        requests.clear()
                        response = await self.a.get(path, params=params)
                        self.assertEqual(requests, [None, "same" if cycle else "next"])
                        self.assertEqual(response.status_code, 409 if cycle else 200, response.text)
                        if not cycle:
                            self.assertEqual(
                                [(r["model"], r["displayName"]) for r in response.json()["items"]],
                                [
                                    ("first", "first"),
                                    ("second", "second"),
                                    ("last", "Last"),
                                    ("unnamed", "unnamed"),
                                ],
                            )
        self.assertFalse(
            any(
                m in ("thread/resume", "thread/start", "thread/settings/update")
                for m, _ in self.wires["alpha"].calls
            )
        )

    async def test_blank_models_are_not_writable_even_if_offered_by_provider(self):
        target = self.ids[0]
        entry = self.runtime.active[target]
        path = f"/api/v2/targets/{target}/threads/{T}"
        epoch = entry.manager.epoch
        response = await self.a.post(
            path + "/resume", json=dict(connectionEpoch=epoch, operationId=str(uuid4()))
        )
        self.assertEqual(response.json()["state"], "confirmed")
        original = entry.rpc.call

        async def catalog(method, params, **kwargs):
            if method == "model/list":
                return {"data": [{"model": " "}, {"model": "secret", "hidden": True}, {"model": "fixture"}]}
            return await original(method, params, **kwargs)

        with patch.object(entry.rpc, "call", catalog):
            for name in (" ", "secret", "fixture"):
                body = dict(connectionEpoch=epoch, operationId=str(uuid4()), model=name)
                response = await self.a.patch(path + "/settings", json=body)
                self.assertEqual(response.json()["state"], "confirmed" if name == "fixture" else "rejected")
        self.assertEqual(
            [p for m, p in self.wires["alpha"].calls if m == "thread/settings/update"],
            [dict(threadId=T, model="fixture")],
        )

    async def test_target_failure_keeps_peer_and_models_and_directories_are_scoped(self):
        self.wires["alpha"].fail_catalog = True
        groups = (await self.a.get("/api/v2/threads")).json()["items"]
        self.assertEqual([g["available"] for g in groups], [False, True])
        failed = await self.a.get("/api/v2/targets/" + self.ids[0] + "/threads")
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.json()["code"], "TARGET_READ_UNAVAILABLE")
        path = "/api/v2/targets/" + self.ids[1]
        dirs = (await self.a.get(path + "/directories")).json()
        self.assertEqual(dirs["paths"], ["/workspace/test"])
        self.assertEqual(
            (await self.a.get(path + "/threads", params={"cursor": dirs["nextCursor"]})).status_code, 409
        )
        self.assertEqual((await self.b.get(path + "/directories")).status_code, 404)
        models = await self.a.get(path + f"/threads/{T}/models")
        self.assertEqual(models.status_code, 200)
        self.assertEqual(models.json()["items"][0]["model"], "fixture")

    async def test_windows_workspace_catalog_preserves_native_path_and_checks_authorization(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        entry = self.runtime.active[target]
        entry.windows = True
        wire = self.wires["alpha"]
        wire.cwd = r"C:\Projects\Fixture"
        folders = await self.a.get(base + "/directories")
        self.assertEqual(folders.status_code, 200, folders.text)
        self.assertEqual(folders.json()["paths"], [wire.cwd])

        async def create(cwd):
            return await self.a.post(
                base + "/threads",
                json={
                    "cwd": cwd,
                    "operationId": str(uuid4()),
                    "connectionEpoch": entry.manager.epoch,
                },
            )

        for cwd in (r"C:relative", r"C:\Projects\..\other", r"\\host\share\folder", r"C:\Projects\outside"):
            self.assertEqual((await create(cwd)).json()["state"], "rejected")
        self.assertFalse(any(method == "fs/getMetadata" for method, _ in wire.calls))
        created = await create(wire.cwd)
        self.assertEqual(created.json()["state"], "confirmed", created.text)
        self.assertEqual(
            [params for method, params in wire.calls if method == "thread/start"], [{"cwd": wire.cwd}]
        )

    async def test_history_search_account_and_explicit_scan_are_scoped(self):
        alpha, beta = self.ids
        one = f"/api/v2/targets/{alpha}"
        two = f"/api/v2/targets/{beta}"
        a = one + f"/threads/{T}"
        b = two + f"/threads/{T}"
        query = {"query": "alpha"}
        self.assertEqual((await self.b.post(a + "/history-search", json=query)).status_code, 404)
        found = (await self.a.post(a + "/history-search", json=query)).json()
        self.assertEqual(found["matches"][0]["excerpt"], "alpha")
        terms = {"query": "HA al", "keywords": True}
        matching = (await self.a.post(a + "/history-search", json=terms)).json()
        self.assertEqual(matching["matches"][0]["excerpt"], "alpha")
        literal = (await self.a.post(a + "/history-search", json={"query": "HA al"})).json()
        self.assertEqual(literal["matches"], [])
        mixed = await self.a.post(
            a + "/history-search", json={**query, "keywords": True, "cursor": found["nextCursor"]}
        )
        self.assertEqual(mixed.status_code, 409)
        self.assertTrue(found["nextCursor"])
        self.assertEqual(
            (
                await self.a.post(b + "/history-search", json={**query, "cursor": found["nextCursor"]})
            ).status_code,
            409,
        )
        self.assertEqual(
            (
                await self.a.post(a + "/history-search", json={**query, "cursor": found["nextCursor"]})
            ).status_code,
            200,
        )
        self.assertFalse(any(m == "thread/resume" for m, _ in self.wires["alpha"].calls))
        preview = (await self.a.get(a + "/items/text", params={"turnId": "turn"})).json()
        self.assertEqual(preview["text"], "alpha")
        self.assertEqual((await self.a.get(one + "/account")).json()["type"], "chatgpt")
        self.assertEqual((await self.a.get(one + "/account/usage")).json()["summary"], {"tokens": 12})
        self.assertEqual((await self.b.get(one + "/account/usage")).status_code, 404)
        self.assertEqual((await self.a.get(a + "/settings")).json()["threadId"], T)
        self.assertEqual((await self.b.post(one + "/scan", json={})).status_code, 404)
        scan = (await self.a.post(one + "/scan", json={})).json()
        self.assertEqual(scan["targetId"], alpha)
        self.assertTrue(scan["total"])
        self.assertFalse(any(m == "thread/resume" for m, _ in self.wires["beta"].calls))
