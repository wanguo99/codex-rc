"""Isolated App Server 0.180.0 config wire fixtures for the update_plan switch."""

import asyncio
import unittest
from unittest.mock import Mock

from codex_rc.domain import Conflict, StaleScope, UncertainOperation
from codex_rc.plan_tool import read_plan_tool, write_plan_tool
from codex_rc.rpc import RpcError

HOME = "/synthetic/.codex"
VERSION = "sha256:" + "a" * 64
NEXT_VERSION = "sha256:" + "b" * 64


def config_path(home):
    return home + ("/config.toml" if home.startswith("/") else "\\config.toml")


def config_read(enabled=None, version=VERSION, home=HOME):
    tools = {} if enabled is None else {"tools": {"update_plan": {"enabled": enabled}}}
    return {
        "config": {"tools": None if enabled is None else {"web_search": None}},
        "origins": {},
        "layers": [
            {
                "name": {"type": "user", "file": config_path(home), "profile": None},
                "version": version,
                "config": tools,
            },
            {
                "name": {"type": "system", "file": "/synthetic/system.toml"},
                "version": "sha256:" + "0" * 64,
                "config": {},
            },
        ],
    }


def config_write(version=NEXT_VERSION, home=HOME):
    return {"status": "ok", "version": version, "filePath": config_path(home), "overriddenMetadata": None}


class ConfigRPC:
    server_version = (0, 180, 0)
    codex_home = HOME

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    async def call(self, method, params, *, before_send=None):
        if before_send:
            before_send()
        self.calls.append((method, params))
        response = next(self.responses)
        if isinstance(response, BaseException):
            raise response
        return response


def override(enabled=True, value=False):
    data = config_read(enabled)
    data["layers"].insert(
        0,
        {
            "name": {"type": "sessionFlags"},
            "version": "sha256:" + "c" * 64,
            "config": {"tools": {"update_plan": {"enabled": value}}},
        },
    )
    return data


class PlanToolTests(unittest.IsolatedAsyncioTestCase):
    async def write(self, rpc, enabled=True, *, matches=None):
        return await write_plan_tool(
            rpc, enabled, matches or (lambda state: state.version == VERSION), before_send=lambda: None
        )

    async def test_empty_explicit_and_inherited_configuration_are_distinct(self):
        for setting, effective in ((None, False), (False, False), (True, True)):
            data = config_read(setting)
            # The typed top-level projection does not include the tool.
            data["config"] = {"private": "fixture only"}
            data["layers"][0]["config"]["private"] = "fixture only"
            rpc = ConfigRPC(data)
            state = await read_plan_tool(rpc)
            self.assertTrue(state.writable)
            self.assertIs(state.enabled, setting)
            self.assertIs(state.effective, effective)
            self.assertEqual(state.version, VERSION)
            self.assertNotIn("fixture only", repr(state))
            self.assertNotIn(VERSION, repr(state))
            self.assertEqual(rpc.calls, [("config/read", {"includeLayers": True, "excludeOrigins": True})])
        inherited = config_read()
        inherited["layers"][1]["config"] = {"tools": {"update_plan": {"enabled": True}}}
        state = await read_plan_tool(ConfigRPC(inherited))
        self.assertTrue(state.writable)
        self.assertIsNone(state.enabled)
        self.assertIs(state.effective, True)

    async def test_unknown_older_or_missing_native_host_never_writes(self):
        for version, home in (
            (None, HOME),
            ((0, 179, 9), HOME),
            ((0, 180), HOME),
            ((0, 180, False), HOME),
            ((0, 180, 0), None),
            ((0, 180, 0), "relative"),
            ((0, 180, 0), "/a/../b"),
        ):
            rpc = ConfigRPC()
            rpc.server_version, rpc.codex_home = version, home
            state = await read_plan_tool(rpc)
            self.assertEqual(state.reason, "unsupported")
            with self.assertRaises(Conflict):
                await self.write(rpc)
            self.assertFalse(rpc.calls)

    async def test_required_layers_and_native_version_fail_closed(self):
        for result in (
            {},
            {"layers": []},
            {"layers": [{}]},
            {"layers": [None]},
            {"layers": list(reversed(config_read()["layers"]))},
            config_read(1),
            config_read("false"),
            config_read(None, "sha256:bad"),
            config_read(True, None),
            config_read(home="/other"),
            RpcError(-32601, "unsupported"),
            RpcError(-32603, "fixture only"),
        ):
            rpc = ConfigRPC(result, result)
            state = await read_plan_tool(rpc)
            self.assertFalse(state.writable)
            self.assertIsNone(state.effective)
            with self.assertRaises(Conflict):
                await self.write(rpc)
            self.assertEqual([name for name, _ in rpc.calls], ["config/read"] * 2)
        for data in (
            {"tools": []},
            {"tools": {"update_plan": True}},
            {"tools": {"update_plan": {"enabled": None}}},
        ):
            malformed = config_read()
            malformed["layers"][0]["config"] = data
            self.assertFalse((await read_plan_tool(ConfigRPC(malformed))).writable)

    async def test_profiles_unknown_policy_and_duplicate_user_layers_cannot_redirect_writes(self):
        profile = config_read()
        profile["layers"][0]["name"]["profile"] = "example"
        disabled = config_read()
        disabled["layers"][0]["disabledReason"] = "fixture only"
        unknown = override()
        unknown["layers"][0]["name"]["type"] = "unrecognized"
        duplicate = config_read()
        duplicate["layers"].insert(0, config_read(True)["layers"][0])
        for result, reason in (
            (profile, "profile"),
            (disabled, "unverified"),
            (unknown, "unverified"),
            (duplicate, "unverified"),
        ):
            rpc = ConfigRPC(result, result)
            self.assertEqual((await read_plan_tool(rpc)).reason, reason)
            with self.assertRaises(Conflict):
                await self.write(rpc)
            self.assertEqual([name for name, _ in rpc.calls], ["config/read"] * 2)

    async def test_explicit_higher_layer_prevents_writes_even_when_values_agree(self):
        for value in (True, False):
            data = override(True, value)
            rpc = ConfigRPC(data, data)
            state = await read_plan_tool(rpc)
            self.assertEqual(state.reason, "overridden")
            self.assertIs(state.enabled, True)
            self.assertIs(state.effective, value)
            self.assertFalse(state.writable)
            with self.assertRaises(Conflict):
                await self.write(rpc, False)
            self.assertFalse(any(method == "config/value/write" for method, _ in rpc.calls))
        ignored = override()
        ignored["layers"][0]["disabledReason"] = "fixture only"
        self.assertTrue((await read_plan_tool(ConfigRPC(ignored))).writable)

    async def test_only_fixed_key_can_be_sent_and_only_internal_version_is_used(self):
        for home, enabled in ((HOME, True), (r"C:\Synthetic User\.codex", False)):
            rpc = ConfigRPC(
                config_read(not enabled, VERSION, home),
                config_write(NEXT_VERSION, home),
                config_read(enabled, NEXT_VERSION, home),
            )
            rpc.codex_home = home
            guard, claim = Mock(), Mock()
            state = await write_plan_tool(
                rpc, enabled, lambda state: state.version == VERSION, before_read=guard, before_send=claim
            )
            self.assertEqual(guard.call_count, 2)
            claim.assert_called_once_with()
            self.assertEqual(state.version, NEXT_VERSION)
            self.assertIs(state.enabled, enabled)
            self.assertEqual(
                rpc.calls,
                [
                    ("config/read", {"includeLayers": True, "excludeOrigins": True}),
                    (
                        "config/value/write",
                        {
                            "keyPath": "tools.update_plan.enabled",
                            "value": enabled,
                            "mergeStrategy": "replace",
                            "expectedVersion": VERSION,
                        },
                    ),
                    ("config/read", {"includeLayers": True, "excludeOrigins": True}),
                ],
            )

    async def test_mismatch_invalid_value_and_noop_never_issue_a_write(self):
        for value in ("yes", 1, None):
            rpc = ConfigRPC()
            with self.assertRaises(Conflict):
                await self.write(rpc, value)
            self.assertFalse(rpc.calls)
        rpc = ConfigRPC(config_read(False, NEXT_VERSION))
        with self.assertRaises(Conflict):
            await self.write(rpc)
        self.assertEqual(len(rpc.calls), 1)
        rpc = ConfigRPC(config_read(True))
        self.assertIs((await self.write(rpc)).enabled, True)
        self.assertEqual(len(rpc.calls), 1)

    async def test_version_conflict_is_recognized_only_from_exact_native_error_data(self):
        info = {"config_write_error_code": "configVersionConflict"}
        error = RpcError.from_wire({"code": -32600, "message": "fixture only", "data": info})
        self.assertEqual(error.reason, "config_version_conflict")
        for bad in (
            {"code": -32600, "message": "configVersionConflict"},
            {"code": -32600, "data": {"config_write_error_code": "ConfigVersionConflict"}},
            {"code": -32603, "data": info},
        ):
            self.assertIsNone(RpcError.from_wire(bad).reason)
        for exc in (error, RpcError(-32601, "fixture only"), RpcError(-32602, "fixture only")):
            rpc = ConfigRPC(config_read(), exc)
            with self.assertRaises(RpcError) as raised:
                await self.write(rpc)
            self.assertEqual(raised.exception.reason, exc.reason)
            self.assertNotIn("fixture only", str(raised.exception))
            self.assertEqual(len(rpc.calls), 2)

    async def test_post_write_failures_are_uncertain_and_never_replayed(self):
        for writes in (
            (RpcError(-32600, "fixture only"),),
            (TimeoutError("fixture only"),),
            (None,),
            ({},),
            (config_write(home="/other"),),
            (config_write(VERSION),),
            (config_write("bad version"),),
            (config_write(), config_read(False, NEXT_VERSION)),
            (config_write(), config_read(True)),
            (config_write(), TimeoutError()),
            (config_write(), RpcError(-32601, "fixture only")),
        ):
            rpc = ConfigRPC(config_read(), *writes)
            with self.assertRaises(UncertainOperation) as raised:
                await self.write(rpc)
            self.assertNotIn("fixture only", str(raised.exception))
            self.assertEqual([name for name, _ in rpc.calls].count("config/value/write"), 1)

    async def test_native_overridden_ack_does_not_claim_effective_enablement(self):
        response = {
            **config_write(),
            "status": "okOverridden",
            "overriddenMetadata": {"message": "fixture only"},
        }
        rpc = ConfigRPC(config_read(), response, config_read(True, NEXT_VERSION))
        result = await self.write(rpc)
        self.assertFalse(result.writable)
        self.assertEqual(result.reason, "overridden")
        self.assertIs(result.enabled, True)
        self.assertIsNone(result.effective)

    async def test_cancellation_and_revocation_interrupt_before_the_native_write(self):
        for error in (StaleScope(), PermissionError(), asyncio.CancelledError()):
            rpc = ConfigRPC(config_read())
            with self.assertRaises(type(error)):
                await write_plan_tool(rpc, True, lambda state: True, before_send=Mock(side_effect=error))
            self.assertEqual(len(rpc.calls), 1)
