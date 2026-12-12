"""Tests for the synthetic load harness, independent of a running service."""

import inspect
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from codex_rc.central.ssh_connector import SSHAppServerTransport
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
        params = {
            "threadId": wire.rows[0]["id"],
            "excludeTurns": True,
            "initialTurnsPage": {"limit": 2, "itemsView": "full", "sortDirection": "desc"},
        }
        await wire.send(json.dumps({"method": "thread/resume", "id": 1, "params": params}))
        response = json.loads(await anext(wire))
        self.assertEqual(response["result"]["thread"]["id"], params["threadId"])
        for change in ({"cwd": "/fixture"}, {"threadId": "not-loaded"}, {"excludeTurns": False}):
            with self.assertRaises(AssertionError):
                await wire.send(json.dumps({"method": "thread/resume", "id": 2, "params": params | change}))
        await wire.close()
