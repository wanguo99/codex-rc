"""Exercise real RPC readers and pending calls with synthetic, controllable wire replies."""

import asyncio
import json
import unittest

from websockets.exceptions import ConnectionClosedError
from websockets.frames import Close

from codex_rc.history_loading import DEFER_OUTPUT, item_page
from codex_rc.rpc import RpcError
from codex_rc.server.history_channel import HistoryIdentityUnavailable, TargetAppServer


ACCOUNT = {
    "account": {"type": "chatgpt"},
    "userId": "fixture-user",
    "workspaceRouting": {"chatgptAccountId": "fixture-workspace"},
}
ROUTING_READY = {
    "method": "account/updated",
    "params": {"authMode": "chatgpt", "planType": "plus", "reason": "workspaceRoutingReady"},
}
PAGE = {
    "threadId": "fixture-thread",
    "turnId": "fixture-turn",
    "cursor": "opaque-page",
    "sortDirection": "desc",
    "limit": 8,
    "deferOutput": DEFER_OUTPUT,
}
ITEM = {"threadId": PAGE["threadId"], "turnId": PAGE["turnId"], "itemIds": ["item"]}
RESULT = {
    "data": [{"turnId": PAGE["turnId"], "item": {"id": "item", "type": "agentMessage", "text": "fixture"}}],
    "nextCursor": "older",
}


class Wire:
    def __init__(self, requests, account):
        self.requests = requests
        self.account = account
        self.sent = []
        self.incoming = asyncio.Queue()
        self.closed = False
        self.identity_events = ()

    async def connect(self):
        return self

    async def close(self):
        self.closed = True
        self.incoming.put_nowait(None)

    def __aiter__(self):
        return self

    async def __anext__(self):
        message = await self.incoming.get()
        if message is None:
            raise StopAsyncIteration
        if isinstance(message, Exception):
            raise message
        return json.dumps(message)

    def reply(self, request, result=RESULT):
        self.incoming.put_nowait({"id": request["id"], "result": result})

    def oversize(self, *, received=False):
        frame = Close(1009, "fixture")
        self.incoming.put_nowait(
            ConnectionClosedError(frame, None) if received else ConnectionClosedError(None, frame)
        )

    async def send(self, raw):
        if self.closed:
            raise AssertionError("Sent on a retired channel")
        message = json.loads(raw)
        self.sent.append(message)
        method = message.get("method")
        if method == "initialized":
            return
        if method in ("thread/items/list", "thread/items/read", "config/read", "thread/queue/list"):
            self.requests.put_nowait((self, message))
            return
        if method == "account/read":
            assert message["params"] == {"refreshToken": False}
            for event in self.identity_events:
                self.incoming.put_nowait(event)
            self.reply(message, self.account)
        elif method == "accountSession/list":
            assert message["params"] == {"refreshWorkspaceMetadata": False}
            active = {
                "sessionId": "selected",
                "isActive": True,
                "userId": ACCOUNT["userId"],
                "selectedWorkspaceAccountId": ACCOUNT["workspaceRouting"]["chatgptAccountId"],
            }
            self.reply(message, {"activeSessionId": active["sessionId"], "sessions": [active]})
        elif method == "thread/loaded/list":
            self.reply(message, {"data": [PAGE["threadId"]]})
        elif method == "initialize":
            self.reply(message, {"codexHome": "/synthetic/.codex", "userAgent": "codex-rc/0.180.0 (Fixture)"})
        else:
            raise AssertionError(f"Unexpected outbound method: {method}")


class Primary(Wire):
    def __init__(self):
        super().__init__(asyncio.Queue(), ACCOUNT)
        self.history_account = ACCOUNT
        self.history_identity_events = ()
        self.children = []

    def history_transport(self):
        if self.closed or any(not channel.closed for channel in self.children):
            raise AssertionError("History opened without a live parent or before previous channel closed")
        channel = Wire(self.requests, self.history_account)
        channel.identity_events = self.history_identity_events
        self.children.append(channel)
        return channel


class HistoryChannelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.primary = Primary()
        self.events = []
        self.rpc = TargetAppServer(self.primary, lambda message, seq: self.events.append(message))
        self.addAsyncCleanup(self.rpc.close)
        await self.rpc.connect()

    async def request(self, method="thread/items/list"):
        channel, message = await asyncio.wait_for(self.primary.requests.get(), 2)
        self.assertIn(channel, self.primary.children)
        self.assertEqual(message["method"], method)
        return channel, message

    def page(self, check=lambda: None, **changes):
        return asyncio.create_task(item_page(self.rpc, PAGE | changes, check))

    async def assert_live(self):
        self.assertFalse(self.rpc.closed.is_set())
        self.assertEqual(await self.rpc.call("thread/loaded/list", {}), {"data": [PAGE["threadId"]]})
        self.assertTrue(self.primary.requests.empty())

    async def test_oversized_config_only_retires_the_guarded_read_channel(self):
        checks = []
        params = {"includeLayers": True, "excludeOrigins": True}
        read = asyncio.create_task(
            self.rpc.call("config/read", params, before_send=lambda: checks.append(True))
        )
        child, message = await self.request("config/read")
        self.assertEqual(message["params"], params)
        self.assertEqual(checks, [True])
        for invalid in ({}, {**params, "cwd": "/x"}, {**params, "includeLayers": 1}):
            for rpc in (self.rpc, self.rpc._history):
                with self.assertRaises(PermissionError):
                    await rpc.call("config/read", invalid)
        with self.assertRaises(PermissionError):
            await self.rpc._history.call("config/value/write", {})
        child.oversize()
        with self.assertRaises(RpcError) as exc:
            await asyncio.wait_for(read, 2)
        self.assertEqual(exc.exception.reason, "history_too_large")
        self.assertTrue(child.closed)
        self.assertFalse(any(m["method"] == "config/read" for m in self.primary.sent))
        await self.assert_live()
        next_page = self.page()
        replacement, request = await self.request()
        self.assertIsNot(replacement, child)
        replacement.reply(request)
        await next_page

    async def test_queue_probe_is_bounded_and_large_input_cannot_close_the_live_channel(self):
        method = "thread/queue/list"
        params = {"threadId": PAGE["threadId"], "limit": 1}
        read = asyncio.create_task(self.rpc.call(method, params))
        child, message = await self.request(method)
        self.assertEqual(message["params"], params)
        for invalid in (
            {"limit": 1},
            {**params, "limit": True},
            {**params, "limit": 2},
            {**params, "threadId": ""},
            {**params, "cursor": "next"},
        ):
            for rpc in (self.rpc, self.rpc._history):
                with self.assertRaises(PermissionError):
                    await rpc.call(method, invalid)
        with self.assertRaises(PermissionError):
            await self.rpc._history.call("thread/unsubscribe", {"threadId": PAGE["threadId"]})
        child.oversize()
        with self.assertRaises(RpcError) as error:
            await asyncio.wait_for(read, 2)
        self.assertEqual(error.exception.reason, "history_too_large")
        self.assertTrue(child.closed)
        self.assertFalse(any(m["method"] == method for m in self.primary.sent))
        await self.assert_live()

    async def test_item_methods_share_lazy_channel_and_live_rpc_remains_independent(self):
        await self.assert_live()
        self.assertEqual(self.primary.children, [])
        first = self.page()
        child, message = await self.request()
        await self.assert_live()
        child.reply(message)
        self.assertEqual(await first, RESULT)
        second = asyncio.create_task(self.rpc.call("thread/items/read", ITEM))
        reused, request = await self.request("thread/items/read")
        self.assertIs(reused, child)
        self.assertEqual(request["params"], ITEM)
        reused.reply(request)
        self.assertEqual(await second, RESULT)
        self.assertEqual(len(self.primary.children), 1)
        for wire in (self.primary, child):
            self.assertEqual(sum(m["method"] == "account/read" for m in wire.sent), 1)
        await self.rpc.close()
        self.assertTrue(child.closed)
        self.assertTrue(self.primary.closed)

    async def test_history_never_claims_approvals_writes_or_broadcasts_events(self):
        task = self.page()
        child, request = await self.request()
        self.assertTrue(self.primary.sent[0]["params"]["capabilities"]["requiredHumanApproval"])
        self.assertEqual(child.sent[0]["params"]["capabilities"], {"experimentalApi": True})
        approval = {"method": "item/commandExecution/requestApproval", "id": 7, "params": {"threadId": "t"}}
        child.incoming.put_nowait(approval)
        child.incoming.put_nowait({"method": "turn/started", "params": {}})
        child.reply(request)
        await task
        self.assertEqual(self.events, [])
        client = self.rpc._history
        for method in ("turn/start", "turn/steer", "thread/resume", "thread/delete", "thread/turns/list"):
            with self.subTest(method=method), self.assertRaises(PermissionError):
                await client.call(method, {})
        with self.assertRaises(PermissionError):
            await client.respond(7, {"decision": "decline"})
        self.assertEqual(child.sent[-1]["method"], "thread/items/list")
        self.primary.incoming.put_nowait(approval)
        await self.assert_live()
        self.assertEqual(self.events, [approval])

    async def test_different_or_unknown_account_fails_before_history_dispatch(self):
        for primary, secondary in (
            (ACCOUNT, ACCOUNT | {"userId": "other-user"}),
            (ACCOUNT, ACCOUNT | {"workspaceRouting": {"chatgptAccountId": "other-workspace"}}),
            ({}, {}),
            (
                {"account": None, "requiresOpenaiAuth": False},
                {"account": {"type": "apiKey"}, "requiresOpenaiAuth": False},
            ),
        ):
            with self.subTest(primary=primary, secondary=secondary):
                self.primary.account, self.primary.history_account = primary, secondary
                with self.assertRaises(HistoryIdentityUnavailable):
                    await self.page()
                self.assertTrue(self.primary.children[-1].closed)
                await self.assert_live()

    async def test_different_identity_shapes_can_resolve_to_same_managed_session(self):
        self.primary.history_account = {"account": {"type": "chatgpt"}}
        task = self.page()
        child, request = await self.request()
        self.assertIn("accountSession/list", [msg["method"] for msg in child.sent])
        child.reply(request)
        self.assertEqual(await task, RESULT)

    async def test_routing_ready_during_item_read_keeps_reply_and_channel(self):
        task = self.page()
        child, request = await self.request()
        child.incoming.put_nowait(ROUTING_READY)
        child.reply(request)
        self.assertEqual(await task, RESULT)
        second = self.page(cursor="older")
        reused, request = await self.request()
        self.assertIs(reused, child)
        reused.incoming.put_nowait(
            ROUTING_READY | {"params": ROUTING_READY["params"] | {"authMode": "chatgptAuthTokens"}}
        )
        reused.reply(request)
        self.assertEqual(await second, RESULT)
        self.assertFalse(child.closed)
        self.assertEqual(self.events, [])
        await self.assert_live()

    async def test_routing_ready_during_identity_read_still_requires_same_owner(self):
        self.primary.history_identity_events = (ROUTING_READY,)
        self.primary.history_account = ACCOUNT | {"userId": "other-user"}
        with self.assertRaises(ConnectionError):
            await self.page()
        self.assertTrue(self.primary.children[-1].closed)
        await self.assert_live()
        self.primary.history_account = ACCOUNT
        async with asyncio.TaskGroup() as group:
            task = group.create_task(item_page(self.rpc, PAGE, lambda: None))
            child, request = await self.request()
            child.reply(request)
        self.assertEqual(task.result(), RESULT)
        self.assertEqual(sum(msg["method"] == "account/read" for msg in self.primary.sent), 2)
        self.assertEqual(sum(msg["method"] == "account/read" for msg in child.sent), 1)
        await self.assert_live()

    async def test_routing_ready_cannot_clear_previous_account_invalidation(self):
        for update in (
            {"params": {"authMode": "apikey", "planType": None, "reason": None}},
            {"params": {"authMode": "chatgpt", "planType": "plus", "reason": "unknown"}},
            {"params": {"authMode": "chatgpt", "planType": "plus", "reason": "futureReason"}},
            {"params": {"authMode": "chatgpt", "planType": "plus"}},
            {"params": {"authMode": None, "planType": None, "reason": "workspaceRoutingReady"}},
            {"params": {"authMode": "apikey", "planType": None, "reason": "workspaceRoutingReady"}},
            ROUTING_READY | {"id": 77},
        ):
            with self.subTest(update=update):
                task = self.page()
                child, request = await self.request()
                child.incoming.put_nowait({"method": "account/updated"} | update)
                child.incoming.put_nowait(ROUTING_READY)
                child.reply(request)
                with self.assertRaises(HistoryIdentityUnavailable):
                    await task
                self.assertTrue(child.closed)
                await self.assert_live()

    async def test_account_change_during_read_discards_reply_and_rechecks_next_channel(self):
        task = self.page()
        child, request = await self.request()
        child.incoming.put_nowait({"method": "account/updated", "params": {}})
        child.reply(request)
        with self.assertRaises(ConnectionError):
            await task
        self.assertTrue(child.closed)
        self.assertEqual(self.events, [])
        self.primary.history_account = ACCOUNT | {"userId": "other-user"}
        with self.assertRaises(ConnectionError):
            await self.page()
        self.assertEqual(len(self.primary.children), 2)
        await self.assert_live()

    async def test_idle_history_account_change_forces_fresh_binding_before_reuse(self):
        first = self.page()
        child, request = await self.request()
        child.reply(request)
        await first
        child.incoming.put_nowait({"method": "account/updated", "params": {}})
        await self.assert_live()
        self.primary.history_account = ACCOUNT | {"userId": "changed-while-idle"}
        with self.assertRaises(ConnectionError):
            await asyncio.wait_for(self.page(), 2)
        self.assertTrue(child.closed)
        self.assertEqual(len(self.primary.children), 2)
        self.assertEqual(sum(m["method"] == "account/read" for m in self.primary.sent), 2)
        await self.assert_live()

    async def test_waiter_revalidates_scope_after_serialization(self):
        first = self.page()
        child, request = await self.request()
        queued = asyncio.Event()
        allowed = True

        def check():
            queued.set()
            if not allowed:
                raise PermissionError("Synthetic scope revoked")

        waiting = self.page(check)
        await asyncio.wait_for(queued.wait(), 2)
        allowed = False
        child.reply(request)
        self.assertEqual(await first, RESULT)
        with self.assertRaises(PermissionError):
            await waiting
        await self.assert_live()

    async def test_cancelling_queued_read_keeps_active_request_but_cancelled_owner_retires_channel(self):
        first = self.page()
        child, request = await self.request()
        queued = asyncio.Event()
        waiter = self.page(queued.set)
        await asyncio.wait_for(queued.wait(), 2)
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        self.assertFalse(child.closed)
        self.assertFalse(first.done())
        self.assertTrue(self.primary.requests.empty())
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        self.assertTrue(child.closed)
        child.reply(request, {"data": [], "nextCursor": "stale"})
        retry = self.page()
        fresh, new_request = await self.request()
        self.assertIsNot(fresh, child)
        fresh.reply(new_request)
        self.assertEqual(await retry, RESULT)
        await self.assert_live()

    async def test_1009_reduces_limit_and_preserves_cursor_until_one_whole_page_arrives(self):
        task = self.page()
        for limit in (8, 4, 2):
            child, request = await self.request()
            self.assertEqual(request["params"], PAGE | {"limit": limit, "deferImages": True})
            if limit == 2:
                child.reply(request)
            else:
                child.oversize(received=limit == 4)
        self.assertEqual(await task, RESULT)
        self.assertEqual([wire.closed for wire in self.primary.children], [True, True, False])
        await self.assert_live()

    async def test_1009_does_not_open_another_channel_after_scope_revocation(self):
        allowed = True

        def check():
            if not allowed:
                raise PermissionError("Synthetic scope revoked")

        task = self.page(check)
        child, _ = await self.request()
        allowed = False
        child.oversize()
        with self.assertRaises(PermissionError):
            await asyncio.wait_for(task, 2)
        self.assertTrue(child.closed)
        self.assertEqual(len(self.primary.children), 1)
        await self.assert_live()

    async def test_native_error_is_not_mistaken_for_a_size_limit(self):
        task = self.page()
        child, request = await self.request()
        error = {"code": -32601, "message": "thread/items/list is not supported yet"}
        child.incoming.put_nowait({"id": request["id"], "error": error})
        with self.assertRaises(RpcError) as exc:
            await asyncio.wait_for(task, 2)
        self.assertEqual(exc.exception.reason, "items_list_unavailable")
        self.assertFalse(child.closed)
        await self.assert_live()

    async def test_single_oversized_item_stops_without_advancing_or_falling_back_to_live(self):
        task = self.page(limit=1)
        child, request = await self.request()
        self.assertEqual(request["params"]["cursor"], PAGE["cursor"])
        child.oversize()
        with self.assertRaises(RpcError) as exc:
            await asyncio.wait_for(task, 2)
        self.assertEqual(exc.exception.reason, "history_too_large")
        self.assertTrue(child.closed)
        self.assertEqual(len(self.primary.children), 1)
        await self.assert_live()

    async def test_oversized_detail_read_is_never_replayed(self):
        task = asyncio.create_task(self.rpc.call("thread/items/read", ITEM))
        child, _ = await self.request("thread/items/read")
        child.oversize()
        with self.assertRaises(RpcError) as exc:
            await asyncio.wait_for(task, 2)
        self.assertEqual(exc.exception.reason, "history_too_large")
        self.assertTrue(child.closed)
        self.assertEqual(len(self.primary.children), 1)
        await self.assert_live()

    async def test_shutdown_interrupts_current_and_queued_reads_without_reopening(self):
        first = self.page()
        child, _ = await self.request()
        queued = asyncio.Event()
        waiting = self.page(queued.set)
        await asyncio.wait_for(queued.wait(), 2)
        await self.rpc.close()
        for task in (first, waiting):
            with self.assertRaises(ConnectionError):
                await asyncio.wait_for(task, 2)
        self.assertTrue(child.closed)
        self.assertEqual(len(self.primary.children), 1)
        self.assertTrue(self.primary.requests.empty())
