import asyncio
import unittest
from unittest.mock import AsyncMock, patch
from codex_rc.rpc import RpcError
from codex_rc.sessions import SessionManager, ThreadState, Conflict
from codex_rc.lifecycle import Lifecycle
from codex_rc.usage import NativeAccountChanged, Usage


def metadata(status="idle", ident="fixture"):
    return {
        "id": ident,
        "status": {"type": status},
        "source": "cli",
        "cwd": "/fixture",
        "model": "model-a",
        "modelProvider": "fixture",
        "reasoningEffort": "medium",
    }


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.m = SessionManager()
        self.m.connected = True
        self.m.synchronized = True
        self.m.rpc = AsyncMock()
        self.s = ThreadState("fixture", metadata(), attached=True)
        self.m.states["fixture"] = self.s
        self.m.created_here.add("fixture")
        self.calls = []
        self.status = "idle"
        self.child = None

        async def call(method, params):
            self.calls.append((method, params))
            if method == "thread/loaded/list":
                return {"data": []}
            if method == "thread/list":
                if params.get("ancestorThreadId"):
                    return {"data": [self.child] if self.child else []}
                self.assertTrue(params["currentAccountOnly"])
                return {"data": [metadata(self.status)]}
            if method == "thread/read":
                return {"thread": metadata(self.status)}
            return {}

        self.m.rpc.call.side_effect = call
        self.service = Lifecycle(self.m)

    async def test_delete_confirmed_via_official_api_only(self):
        await self.service.change("fixture", "delete")
        self.assertEqual(self.calls[-1], ("thread/delete", {"threadId": "fixture"}))
        self.assertNotIn("fixture", self.m.states)
        self.assertNotIn("fixture", self.m.created_here)
        self.assertGreater(self.m.catalog_revision, 0)
        self.assertFalse(any(method == "turn/interrupt" for method, _ in self.calls))

    async def test_blocks_active_and_active_descendant(self):
        self.status = "active"
        with self.assertRaises(Conflict):
            await self.service.change("fixture", "delete")
        self.status = "idle"
        self.child = metadata("active", "child")
        with self.assertRaises(Conflict):
            await self.service.change("fixture", "archive")
        self.assertFalse(any(method in {"thread/delete", "thread/archive"} for method, _ in self.calls))

    async def test_rename_uses_same_id(self):
        await self.service.change("fixture", "rename", name="Example")
        self.assertEqual(self.calls[-1], ("thread/name/set", {"threadId": "fixture", "name": "Example"}))
        self.assertEqual(self.s.summary()["title"], "Example")


class UsageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.m = SessionManager()
        self.m.connected = self.m.synchronized = True
        self.m.rpc = AsyncMock()
        self.m.states["fixture"] = ThreadState("fixture", metadata(), attached=True)
        self.calls = []

        async def call(method, params, *, before_send=None):
            if before_send:
                before_send()
            self.calls.append((method, params))
            if method == "permissionProfile/list":
                self.assertEqual(params["cwd"], "/fixture")
                return {"data": [{"id": "allowed", "allowed": True}, {"id": "denied", "allowed": False}]}
            if method == "model/list":
                return {
                    "data": [
                        {
                            "model": "model-a",
                            "displayName": "A",
                            "supportedReasoningEfforts": [{"reasoningEffort": "medium"}],
                            "serviceTiers": [],
                        },
                        {"model": "model-default", "supportedReasoningEfforts": None, "serviceTiers": None},
                    ]
                }
            if method == "thread/read":
                return {"thread": dict(self.m.states["fixture"].metadata)}
            if method == "account/rateLimits/read":
                return {
                    "rateLimitsByLimitId": {
                        "bucket": {"primary": {"usedPercent": 25, "windowDurationMins": 90, "resetsAt": 1234}}
                    }
                }
            return {}

        self.m.rpc.call.side_effect = call
        self.service = Usage(self.m)

    async def test_preference_account_does_not_wait_for_quota_and_coalesces_reads(self):
        quota_started, release = asyncio.Event(), asyncio.Event()
        identity_reads = 0

        async def call(method, params):
            nonlocal identity_reads
            if method == "account/rateLimits/read":
                quota_started.set()
                await release.wait()
                return {}
            self.assertEqual(method, "account/read")
            identity_reads += 1
            await asyncio.sleep(0)
            return {
                "account": {"type": "chatgpt"},
                "userId": "u",
                "workspaceRouting": {"chatgptAccountId": "w"},
            }

        self.m.rpc.call.side_effect = call
        quota = asyncio.create_task(self.service.limits())
        try:
            async with asyncio.timeout(2):
                await quota_started.wait()
                read = self.service.account_scope
                self.assertEqual(await asyncio.gather(read(), read()), ["u:w", "u:w"])
                self.assertEqual(await read(), "u:w")
                self.assertEqual(identity_reads, 1)
                self.assertFalse(quota.done())
        finally:
            release.set()
            await quota

    async def test_workspace_identity_reads_the_active_managed_session(self):
        selected = {
            "sessionId": "active",
            "isActive": True,
            "userId": "fixture-user",
            "selectedWorkspaceAccountId": "fixture-workspace",
        }
        read = {"account": {"type": "chatgpt"}, "userId": "fixture-user"}
        sessions = {"activeSessionId": "active", "sessions": [selected]}
        self.m.rpc.call.side_effect = [read, sessions]
        self.assertEqual(await self.service.account_identity(), ("fixture-user", "fixture-workspace"))
        self.m.rpc.call.assert_awaited_with(
            "accountSession/list", {"refreshWorkspaceMetadata": False}, timeout=3
        )
        for account_list in (
            {**sessions, "activeSessionId": "different"},
            {**sessions, "sessions": [{**selected, "userId": "different"}]},
            {**sessions, "sessions": [{**selected, "selectedWorkspaceAccountId": None}]},
            {**sessions, "sessions": [selected, {**selected, "sessionId": "ambiguous"}]},
            RpcError(-32601, "Unsupported"),
        ):
            with self.subTest(account_list=account_list):
                self.service.cache.clear()
                self.m.rpc.call.side_effect = [read, account_list]
                self.assertIsNone(await self.service.account_identity())

        self.service.cache.clear()
        self.m.rpc.call.side_effect = [{"account": {"type": "apiKey"}}]
        self.assertIsNone(await self.service.account_identity())
        self.m.rpc.call.assert_awaited_with("account/read", {"refreshToken": False})

    async def test_fresh_identity_is_bounded_independent_and_old_probes_do_not_overwrite_new(self):
        started = asyncio.Queue()
        replies = [asyncio.Event() for _ in range(5)]
        count = 0

        async def account_read(method, params):
            nonlocal count
            self.assertEqual((method, params), ("account/read", {"refreshToken": False}))
            index = count
            count += 1
            started.put_nowait(index)
            await replies[index].wait()
            return {
                "account": {"type": "chatgpt"},
                "userId": "fixture-user",
                # The two successful reads must confirm the same account.
                # Earlier contradictory probes are delivered after both.
                "workspaceRouting": {
                    "chatgptAccountId": f"workspace-{index}" if index < 3 else "workspace-4"
                },
            }

        self.m.rpc.call.side_effect = account_read
        async with self.service.lock:  # Simulate an unrelated, slow quota lookup.
            probes = [asyncio.create_task(self.service.account_identity(fresh=True)) for _ in replies]
            try:
                async with asyncio.timeout(2):
                    for index in range(4):
                        self.assertEqual(await started.get(), index)
                    await asyncio.sleep(0)
                    self.assertEqual(count, 4)
                    replies[3].set()
                    self.assertEqual(await started.get(), 4)
                    replies[4].set()
                    self.assertEqual(await probes[4], ("fixture-user", "workspace-4"))
            finally:
                for reply in replies:
                    reply.set()
                results = await asyncio.gather(*probes, return_exceptions=True)
        self.assertEqual(count, 5)
        self.assertEqual(results[3], ("fixture-user", "workspace-4"))
        for late in results[:3]:
            self.assertIsInstance(late, Conflict)
        self.assertEqual(await self.service.account_identity(), ("fixture-user", "workspace-4"))
        self.assertEqual(count, 5)
        self.m.rpc.call.side_effect = [
            {"account": {"type": "chatgpt"}, "userId": "fixture-user"},
            TimeoutError(),
        ]
        with self.assertRaises(TimeoutError):
            await self.service.account_identity(fresh=True)

    async def test_overlapping_operation_cannot_replace_a_published_private_identity(self):
        pending = asyncio.Queue()
        epoch = self.m.epoch

        async def account_read(method, params):
            reply = asyncio.get_running_loop().create_future()
            pending.put_nowait(reply)
            return await reply

        def identity(workspace):
            return {
                "account": {"type": "chatgpt"},
                "userId": "fixture-user",
                "workspaceRouting": {"chatgptAccountId": workspace},
            }

        self.m.rpc.call.side_effect = account_read
        async with asyncio.timeout(2):
            private = asyncio.create_task(self.service.account_scope())
            first = await pending.get()
            write = asyncio.create_task(self.service.account_identity(fresh=True, allow_accountless=True))
            second = await pending.get()
            first.set_result(identity("first"))
            self.assertEqual(await private, "fixture-user:first")
            self.assertEqual(self.service.observed_account_scope(), "fixture-user:first")
            second.set_result(identity("changed"))
            with self.assertRaises(Conflict):
                await write
        self.assertFalse(self.m.connected)
        self.assertNotEqual(self.m.epoch, epoch)
        self.assertIsNone(self.service.observed_account_scope())

    async def test_explicit_signout_or_api_key_retires_a_published_preference_identity(self):
        signed_in = {
            "account": {"type": "chatgpt"},
            "userId": "fixture-user",
            "workspaceRouting": {"chatgptAccountId": "fixture-workspace"},
        }
        for account in (None, {"type": "apiKey"}):
            for operation in (False, True):
                with self.subTest(account=account, operation=operation):
                    manager = SessionManager()
                    manager.connected = manager.synchronized = True
                    manager.rpc = AsyncMock()
                    epoch = manager.epoch
                    service = Usage(manager)
                    manager.rpc.call.side_effect = [
                        signed_in,
                        {"account": account, "requiresOpenaiAuth": True},
                    ]
                    self.assertEqual(await service.account_scope(), "fixture-user:fixture-workspace")
                    with self.assertRaises(NativeAccountChanged):
                        await service.account_identity(fresh=True, allow_accountless=operation)
                    self.assertNotEqual(manager.epoch, epoch)
                    self.assertFalse(manager.connected)
                    self.assertIsNone(service.observed_account_scope())

    async def test_inconclusive_operation_probe_neither_admits_a_write_nor_retires_the_account(self):
        epoch = self.m.epoch
        self.m.rpc.call.side_effect = [
            {"account": {"type": "chatgpt"}, "userId": "u", "workspaceRouting": {"chatgptAccountId": "w"}},
            {"account": None},
            {"requiresOpenaiAuth": True},
        ]
        self.assertEqual(await self.service.account_scope(), "u:w")
        for _ in range(2):
            self.assertIsNone(await self.service.account_identity(fresh=True, allow_accountless=True))
        self.assertTrue(self.m.connected)
        self.assertEqual(self.m.epoch, epoch)

    async def test_late_private_probe_cannot_retire_newer_verified_operation_identity(self):
        started = asyncio.Event()
        release = asyncio.Event()
        epoch = self.m.epoch

        async def account_read(method, params):
            first = not started.is_set()
            if first:
                started.set()
                await release.wait()
            return {
                "account": {"type": "chatgpt"},
                "userId": "fixture-user",
                "workspaceRouting": {"chatgptAccountId": "old" if first else "new"},
            }

        self.m.rpc.call.side_effect = account_read
        async with asyncio.timeout(2):
            late = asyncio.create_task(self.service.account_identity(fresh=True))
            await started.wait()
            try:
                current = await self.service.account_identity(fresh=True, allow_accountless=True)
                self.assertEqual(current, ("fixture-user", "new"))
            finally:
                release.set()
            with self.assertRaises(Conflict):
                await late
            self.assertTrue(self.m.connected)
            self.assertEqual(self.m.epoch, epoch)
            self.assertEqual(await self.service.account_identity(), current)
            self.m.rpc.call.return_value = {
                "account": {"type": "chatgpt"},
                "userId": "fixture-user",
                "workspaceRouting": {"chatgptAccountId": "changed"},
            }
            self.m.rpc.call.side_effect = None
            with self.assertRaises(Conflict):
                await self.service.account_identity(fresh=True)
            self.assertFalse(self.m.connected)
            self.assertNotEqual(self.m.epoch, epoch)

    async def test_model_validation_and_whitelist(self):
        await self.service.change("fixture", {"model": "model-a", "effort": "medium"})
        self.assertEqual(
            self.calls[-1],
            ("thread/settings/update", {"threadId": "fixture", "model": "model-a", "effort": "medium"}),
        )
        with self.assertRaises(Conflict):
            await self.service.change("fixture", {"model": "model-a", "effort": "unsupported"})
        with self.assertRaises(Conflict):
            await self.service.change("fixture", {"approvalPolicy": "never"})
        self.assertEqual(sum(x[0] == "thread/settings/update" for x in self.calls), 1)

    async def test_model_without_optional_capabilities_only_forwards_the_model(self):
        fields = {"model": "model-default"}
        await self.service.change("fixture", fields)
        for option in ({"effort": "medium"}, {"serviceTier": "fast"}):
            with self.assertRaises(Conflict):
                await self.service.change("fixture", fields | option)
        self.assertEqual(
            [params for method, params in self.calls if method == "thread/settings/update"],
            [{"threadId": "fixture", **fields}],
        )

    async def test_profile_requires_named_allowed_choice_and_no_pending_interaction(self):
        await self.service.change_profile("fixture", "allowed")
        self.assertEqual(
            self.calls[-1], ("thread/settings/update", {"threadId": "fixture", "permissions": "allowed"})
        )
        for invalid in ("denied", "missing"):
            with self.assertRaises(Conflict):
                await self.service.change_profile("fixture", invalid)
        self.m.states["fixture"].pending_uncertain = True
        with self.assertRaises(Conflict):
            await self.service.change_profile("fixture", "allowed")
        self.assertEqual(sum(method == "thread/settings/update" for method, _ in self.calls), 1)

    async def test_profile_applies_to_subsequent_turns_while_active(self):
        state = self.m.states["fixture"]
        state.active_turn = "running"
        state.metadata["status"] = {"type": "active", "activeFlags": []}
        await self.service.change_profile("fixture", "allowed")
        self.assertEqual(state.active_turn, "running")
        self.assertEqual(
            self.calls[-1], ("thread/settings/update", {"threadId": "fixture", "permissions": "allowed"})
        )
        state.metadata["status"]["activeFlags"] = ["waitingOnApproval"]
        with self.assertRaises(Conflict):
            await self.service.change_profile("fixture", "allowed")
        self.assertEqual(sum(method == "thread/settings/update" for method, _ in self.calls), 1)

    async def test_quota_dynamic_window_and_epoch_invalidation(self):
        a = await self.service.limits()
        self.assertEqual(a["items"][0]["windows"][0]["durationMinutes"], 90)
        await self.service.limits()
        self.assertEqual(sum(x[0] == "account/rateLimits/read" for x in self.calls), 1)
        epoch = self.m.epoch
        self.m.event({"method": "account/updated", "params": {}}, 1)
        self.assertNotEqual(epoch, self.m.epoch)
        self.assertFalse(self.m.connected)
        with self.assertRaises(Conflict):
            await self.service.limits()
        self.assertEqual(sum(x[0] == "account/rateLimits/read" for x in self.calls), 1)

    async def test_quota_events_do_not_shorten_auto_refresh_interval(self):
        with patch("codex_rc.usage.monotonic", return_value=100):
            await self.service.limits()
        self.m.event({"method": "account/rateLimits/updated", "params": {}}, 1)
        with patch("codex_rc.usage.monotonic", return_value=120):
            await self.service.limits()
        self.assertEqual(sum(x[0] == "account/rateLimits/read" for x in self.calls), 1)
        with patch("codex_rc.usage.monotonic", return_value=131):
            await self.service.limits()
        self.assertEqual(sum(x[0] == "account/rateLimits/read" for x in self.calls), 2)

    async def test_usage_and_settings_events(self):
        s = self.m.states["fixture"]
        s.apply(
            {
                "method": "thread/settings/updated",
                "params": {"threadSettings": {"model": "model-b", "effort": "high"}},
            }
        )
        s.apply(
            {
                "method": "thread/tokenUsage/updated",
                "params": {
                    "tokenUsage": {
                        "last": {"totalTokens": 10},
                        "total": {"totalTokens": 100},
                        "modelContextWindow": 1000,
                    }
                },
            }
        )
        self.assertEqual(s.summary()["model"], "model-b")
        self.assertEqual(s.summary()["tokenUsage"]["last"]["totalTokens"], 10)
