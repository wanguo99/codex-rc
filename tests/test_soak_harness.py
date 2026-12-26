"""Tests for the synthetic load harness, independent of a running service."""

import inspect
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from codex_rc.server.ssh_connector import SSHAppServerTransport
from scripts.soak_fixture import SyntheticTransports


class SyntheticTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_factory_matches_ssh_and_never_requests_daemon_start(self):
        factory = SyntheticTransports(threads=2, slow_ms=0)

        def inputs(fn):
            return [
                (key, value.kind, value.default) for key, value in inspect.signature(fn).parameters.items()
            ]

        self.assertEqual(inputs(factory), inputs(SSHAppServerTransport))
        grant = Mock(side_effect=AssertionError("No process launch allowed"))
        wire = factory(SimpleNamespace(username="synthetic-target-0-0"), object(), authorize_start=grant)
        await wire.connect()
        self.assertEqual(len(wire.rows), 2)
        for method in ("turn/start", "turn/steer", "thread/start", "thread/delete", None):
            with self.assertRaises(AssertionError):
                await wire.send(json.dumps({"id": 3, "method": method}))
        grant.assert_not_called()
        await wire.close()
        self.assertTrue(wire.closed)
        with self.assertRaises(TypeError):
            factory(None, None, extra_callback=grant)

    async def test_simulator_can_attach_only_to_an_existing_synthetic_thread(self):
        factory = SyntheticTransports(threads=1, slow_ms=0)
        wire = factory(SimpleNamespace(username="synthetic-target-0-0"), object())
        wire.turns.extend({**wire.turns[0], "id": turn} for turn in ("older", "oldest"))
        page = {"limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"}
        params = {
            "threadId": wire.rows[0]["id"],
            "excludeTurns": True,
            "initialTurnsPage": page,
        }
        await wire.send(json.dumps({"method": "thread/resume", "id": 1, "params": params}))
        response = json.loads(await anext(wire))
        self.assertEqual(response["result"]["thread"]["id"], params["threadId"])
        first = response["result"]["initialTurnsPage"]
        self.assertEqual(first["data"], wire.turns[:1])
        self.assertEqual(first["data"][0]["items"], [])
        self.assertEqual(first["data"][0]["itemsView"], "notLoaded")
        for change in (
            {"cwd": "/fixture"},
            {"threadId": "not-loaded"},
            {"excludeTurns": False},
            {"initialTurnsPage": page | {"itemsView": "full"}},
            {"initialTurnsPage": page | {"limit": 24}},
            {"initialTurnsPage": page | {"limit": True}},
            {"initialTurnsPage": page | {"sortDirection": "asc"}},
        ):
            with self.assertRaises(AssertionError):
                await wire.send(json.dumps({"method": "thread/resume", "id": 2, "params": params | change}))
        fallback = dict(page, threadId=params["threadId"], cursor=None)
        await wire.send(json.dumps({"method": "thread/turns/list", "id": 3, "params": fallback}))
        self.assertEqual(json.loads(await anext(wire))["result"], first)
        earlier = dict(fallback, cursor=first["nextCursor"], limit=2)
        await wire.send(json.dumps({"method": "thread/turns/list", "id": 4, "params": earlier}))
        self.assertEqual(
            json.loads(await anext(wire))["result"], {"data": wire.turns[1:], "nextCursor": None}
        )
        for change in ({"limit": 24}, {"itemsView": "full"}, {"cursor": ""}):
            with self.assertRaises(AssertionError):
                await wire.send(
                    json.dumps({"method": "thread/turns/list", "id": 5, "params": earlier | change})
                )
        await wire.close()

    async def test_history_channel_is_read_only_and_independent_of_event_sequence(self):
        wire = SyntheticTransports(1, 0)(SimpleNamespace(username="synthetic-target-0-0"), object())
        await wire.connect()
        history = await wire.history_transport().connect()
        with self.assertRaises(AssertionError):
            wire.history_transport()

        async def read(method, **params):
            await history.send(json.dumps({"id": 1, "method": method, "params": params}))
            return json.loads(await anext(history))["result"]

        await read("initialize", capabilities={"experimentalApi": True})
        await history.send(json.dumps({"method": "initialized"}))
        self.assertEqual((await read("account/read", refreshToken=False))["userId"], wire.name)
        sessions = await read("accountSession/list", refreshWorkspaceMetadata=False)
        self.assertEqual(sessions["sessions"][0]["userId"], wire.name)
        page = dict(threadId=wire.rows[0]["id"], limit=4, sortDirection="desc", deferImages=True)
        single = dict(page, turnId="synthetic-turn")
        defer = {"commandExecution": True, "mcpToolCall": True}
        items = await read("thread/items/list", **single, deferOutput=defer)
        self.assertEqual(items["data"][0]["item"]["text"], wire.name)
        self.assertEqual(await read("thread/items/list", **page), items)
        self.assertEqual(await read("thread/items/list", **single), items)
        identity = dict(threadId=page["threadId"], turnId=single["turnId"], itemIds=["synthetic-message"])
        for options in ({}, {"deferImages": True}):
            entry = await read("thread/items/read", **identity, **options)
            self.assertEqual(entry["data"], items["data"])
        for params in (
            page | {"deferOutput": defer},
            single | {"deferOutput": True},
            single | {"deferOutput": {"commandExecution": True}},
            single | {"threadId": "foreign"},
            single | {"turnId": "foreign"},
            single | {"deferImages": False},
            single | {"limit": 17},
            single | {"cursor": ""},
        ):
            with self.assertRaises(AssertionError):
                await read("thread/items/list", **params)
        for method, params in (
            ("initialize", {"capabilities": {"experimentalApi": True, "requiredHumanApproval": True}}),
            ("account/read", {"refreshToken": True}),
            ("accountSession/list", {"refreshWorkspaceMetadata": True}),
            ("thread/items/read", identity | {"itemIds": ["foreign"]}),
            ("thread/list", {}),
            ("thread/resume", {}),
            ("thread/turns/list", {}),
            ("turn/start", {}),
        ):
            with self.assertRaises(AssertionError):
                await read(method, **params)
        with self.assertRaises(AssertionError):
            await wire.send(json.dumps({"method": "thread/items/list", "id": 1, "params": page}))
        self.assertEqual(wire.notify_usage(), 1)
        self.assertEqual(json.loads(await anext(wire))["method"], "account/rateLimits/updated")
        await history.close()
        self.assertFalse(wire.closed)
        replacement = wire.history_transport()
        await wire.close()
        self.assertTrue(replacement.closed)
        with self.assertRaises(ConnectionError):
            wire.history_transport()


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_queued_rpc_replies_count_towards_the_native_revision(self):
        wire = SyntheticTransports(1, 0)(SimpleNamespace(username="synthetic-target-0-0"), object())
        await wire.send(json.dumps({"method": "initialize", "id": 1}))
        self.assertEqual(wire.notify_usage(), 2)
        self.assertEqual(json.loads(await anext(wire))["id"], 1)
        self.assertEqual(json.loads(await anext(wire))["method"], "account/rateLimits/updated")
        self.assertEqual(wire.notify_usage(), 3)
        await wire.close()
        with self.assertRaises(ConnectionError):
            wire.notify_usage()

    def test_wrong_epoch_repeated_frame_and_other_device_cannot_fill_a_gap(self):
        from scripts.soak_evidence import DeliveryLedger

        samples = []
        ledger = DeliveryLedger([["a"], ["a"], ["b"]], samples)

        def frame(target="a", rev=1, epoch="new"):
            return {target: {"epoch": epoch, "revision": rev}}

        ledger.observe(0, frame(), 1)
        ledger.observe(1, frame(), 1)
        ledger.observe(2, frame("b"), 1)
        self.assertTrue(ledger.ready({"a": "new", "b": "new"}))
        ledger.expect("a", "new", 2, 2)
        ledger.observe(0, frame(rev=2), 2.25)
        ledger.observe(0, frame(rev=2), 2.5)
        ledger.observe(1, frame(rev=2, epoch="old"), 2.75)
        ledger.observe(1, frame(rev=3), 3)
        with self.assertRaisesRegex(ValueError, "owner"):
            ledger.observe(2, frame(rev=2), 3.5)
        self.assertEqual(samples, [250])
        self.assertEqual(ledger.summary()["pending"], 1)
        ledger.timeout()
        self.assertEqual(
            ledger.summary(),
            dict(
                injected=1,
                expected=2,
                matched=1,
                pending=0,
                initialFrames=3,
                offlineTargets=0,
                duplicates=1,
                frames=8,
                unexpected=1,
                coalesced=0,
                timeouts=1,
            ),
        )
        ledger.disconnect(0)
        self.assertFalse(ledger.ready({"a": "new", "b": "new"}))
        with self.assertRaisesRegex(ValueError, "ready"):
            ledger.expect("a", "new", 4, 5)

    def test_burst_coverage_is_not_an_additional_latency_sample(self):
        from scripts.soak_evidence import DeliveryLedger

        samples = []
        ledger = DeliveryLedger([["a"]], samples)
        ledger.observe(0, {"a": {"epoch": "x", "revision": 0}}, 1)
        ledger.expect("a", "x", 1, 2, burst=True)
        ledger.expect("a", "x", 2, 3)
        ledger.observe(0, {"a": {"epoch": "x", "revision": 2}}, 3.125)
        ledger.observe(0, {}, 4)
        self.assertEqual(samples, [125])
        self.assertEqual(ledger.summary()["coalesced"], 1)
        self.assertEqual(ledger.summary()["offlineTargets"], 1)
        self.assertFalse(ledger.pending)


class SoakGateTests(unittest.TestCase):
    """Small self-consistent synthetic reports for validator tests only, never release evidence."""

    def setUp(self):
        from scripts.soak_evidence import SCHEMA

        self.now = 100000
        self.build = {
            "commit": "a" * 40,
            "sourceAndBundleSha256": "b" * 64,
            "bundlePresent": True,
            "clean": True,
        }
        self.settings = {
            "users": 5,
            "targets": 10,
            "metadata": 1000,
            "browserClients": 10,
            "intervalSeconds": 1.5,
            "slowTargetMs": 0,
            "faultIntervalSeconds": 180,
            "restartEvery": 12,
        }
        client = dict(
            frames=8500,
            initialFrames=40,
            offlineTargets=88,
            expected=16000,
            matched=16000,
            duplicates=0,
            timeouts=0,
            unexpected=0,
            coalesced=0,
        )
        delivery = {k: v * 10 for k, v in client.items()} | dict(injected=80000, pending=0)
        read = dict(attempts=50000, valid=49999, empty=1, plannedFaults=1, errors=0)
        samples = dict(catalog=499990, transcript=499990, events=160000)
        latency = {
            name: dict(
                unit="ms",
                totalObserved=count,
                sampleCount=10000 if name in samples else 4096,
                windowSize=10000 if name in samples else 4096,
                p50=1,
                p95=2,
                p99=3,
            )
            for name, count in (samples | dict(eventLoopLag=310000, sqliteWriterReservation=310000)).items()
        }
        self.report = {
            "schemaVersion": SCHEMA,
            "observer": "ASGI",
            "runId": "00000000-0000-4000-8000-000000000001",
            "baselineRunId": None,
            "complete": True,
            "errors": [],
            "durationSeconds": 86400,
            "elapsedSeconds": 86401,
            "startedAt": 100,
            "finishedAt": 86501,
            **self.settings,
            "counts": samples
            | dict(isolation=30000, faults=440, revocations=479, staleWrites=830, runtimeRestarts=39),
            "p95Ms": dict.fromkeys(samples, 2),
            "clients": [client | {"catalog": read.copy(), "transcript": read.copy()} for _ in range(10)],
            "delivery": delivery,
            "observations": dict(build=self.build.copy(), unknownOperations=0, http429=0, latency=latency),
        }

    def accept(self, data):
        from scripts.soak_evidence import baseline_ready

        return baseline_ready(data, build=self.build, settings=self.settings, now=self.now)

    def test_completed_matching_report_required(self):
        self.assertTrue(self.accept(self.report))
        for change in (
            {"complete": False},
            {"complete": 1},
            {"elapsedSeconds": 86400, "durationSeconds": 86401},
            {"durationSeconds": 90},
            {"durationSeconds": 259200},
            {"errors": ["synthetic failure"]},
            {"finishedAt": None},
            {"startedAt": 0},
            {"runId": ""},
            {"baselineRunId": "already a candidate"},
            {"intervalSeconds": 30},
            {"users": 1},
            {"clients": []},
            {"observations": {}},
            {"metadata": 10},
            {"elapsedSeconds": float("nan")},
            {"counts": {"catalog": 1}},
            {"delivery": None},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.accept(self.report | change)
        self.now += 86400
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.accept(self.report)

    def test_http_success_does_not_replace_delivery_or_per_device_evidence(self):
        from copy import deepcopy

        for path, value in (
            (("delivery", "matched"), 0),
            (("delivery", "unexpected"), 1),
            (("delivery", "pending"), 1),
            (("observations", "latency", "events", "sampleCount"), 0),
            (("observations", "latency", "events", "p95"), None),
            (("observations", "build", "commit"), "c" * 40),
            (("observations", "build", "sourceAndBundleSha256"), "c" * 64),
            (("observations", "http429"), 1),
            (("observations", "unknownOperations"), 1),
            (("clients", 0, "transcript", "valid"), 0),
            (("clients", 1, "catalog", "errors"), 1),
            (("clients", 3, "matched"), 1),
            (("clients", 6, "frames"), 0),
            (("counts", "isolation"), 0),
            (("counts", "revocations"), 0),
            (("counts", "staleWrites"), 0),
            (("counts", "runtimeRestarts"), 0),
        ):
            data = deepcopy(self.report)
            node = data
            for field in path[:-1]:
                node = node[field]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.accept(data)
        self.report["clients"][0]["duplicates"] = 1000
        self.report["delivery"]["duplicates"] = 1000
        with self.assertRaisesRegex(ValueError, "device"):
            self.accept(self.report)
