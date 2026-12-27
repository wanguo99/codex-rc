import base64
import io
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from PIL import Image
from codex_rc.attachments import image_inputs
from codex_rc.sessions import SessionManager, Conflict
from codex_rc.rpc import RpcError
from codex_rc.workspaces import Workspaces
from test_sessions import metadata


class ImageTests(unittest.TestCase):
    def test_declared_decoder_only_for_upload_and_preview(self):
        for fmt in ("PNG", "JPEG", "WEBP"):
            stream = io.BytesIO()
            Image.new("RGB", (16, 16)).save(stream, format=fmt)
            data = f"data:image/{fmt.lower()};base64," + base64.b64encode(stream.getvalue()).decode()
            for preview in (False, True):
                with (
                    self.subTest(fmt=fmt, preview=preview),
                    patch.object(Image, "open", wraps=Image.open) as opened,
                ):
                    self.assertTrue(
                        image_inputs([data], preview=preview)[0]["url"].startswith("data:image/jpeg;")
                    )
                    self.assertEqual(opened.call_args.kwargs["formats"], (fmt,))

    def test_disguised_tiff_never_reaches_tiff_decoder(self):
        stream = io.BytesIO()
        Image.new("RGB", (8, 8)).save(stream, format="TIFF")
        raw = base64.b64encode(stream.getvalue()).decode()
        with patch.dict(Image.OPEN, {"TIFF": (lambda *_: self.fail("TIFF decoder invoked"), None)}):
            for fmt in ("png", "jpeg", "webp"):
                with self.subTest(fmt=fmt), self.assertRaises(ValueError):
                    image_inputs([f"data:image/{fmt};base64,{raw}"])

    def test_bounded_actual_raster_and_no_url(self):
        stream = io.BytesIO()
        Image.new("RGB", (16, 16), (12, 34, 56)).save(stream, format="PNG")
        data = "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()
        image = image_inputs([data])[0]
        self.assertEqual(image["type"], "image")
        self.assertTrue(image["url"].startswith("data:image/jpeg;base64,"))
        with self.assertRaises(ValueError):
            image_inputs(["https://example.invalid/image.png"])
        with self.assertRaises(ValueError):
            image_inputs(["data:image/svg+xml;base64,YQ=="])
        with self.assertRaises(ValueError):
            image_inputs(["data:image/png;base64,YQ=="])


class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_uses_current_account_cwd_and_native_verification(self):
        cwd = "/fixture/remote-only"
        m = SessionManager()
        m.connected = m.synchronized = True
        m.rpc = AsyncMock()
        authorized = []

        async def call(method, params, *, before_send=None):
            if method == "thread/list":
                self.assertTrue(params["currentAccountOnly"])
                self.assertFalse(params["archived"])
                self.assertTrue(params["useStateDbOnly"])
                self.assertEqual(params["cwd"], cwd)
                return {"data": [dict(metadata("saved"), cwd=cwd)]}
            if method == "fs/getMetadata":
                self.assertEqual(params, {"path": cwd})
                return {"isDirectory": True, "isFile": False, "isSymlink": False}
            self.assertEqual(method, "thread/start")
            self.assertEqual(params, {"cwd": cwd})
            before_send()
            return {"thread": dict(metadata("created"), cwd=cwd)}

        m.rpc.call.side_effect = call
        service = Workspaces(m)
        ident = await service.start_remote(
            cwd, authorize=lambda: None, before_send=lambda: authorized.append(True)
        )
        self.assertEqual(authorized, [True])
        self.assertEqual(ident, "created")
        self.assertTrue(m.states[ident].attached)
        self.assertIn(ident, m.created_here)
        # A blank thread may not yet have a persisted history.
        m.rpc.call.side_effect = [
            RpcError(-32600, "RPC error", reason="history_not_materialized"),
            RpcError(-32601, "RPC error", reason="items_list_unavailable"),
            RpcError(-32600, "RPC error", reason="history_not_materialized"),
        ]
        self.assertEqual(await m.history.transcript(ident, None), {"turns": [], "nextCursor": None})
        self.assertEqual(
            await m.history.last_message_time(ident), {"lastMessageAt": None, "lastInputAt": None}
        )
        self.assertEqual(
            [call.args[0] for call in m.rpc.call.await_args_list],
            [
                "thread/list",
                "fs/getMetadata",
                "thread/start",
                "thread/turns/list",
                "thread/items/list",
                "thread/turns/list",
            ],
        )
        for call in m.rpc.call.await_args_list[3::2]:
            params = call.args[1]
            self.assertEqual(
                (params["threadId"], params["limit"], params["itemsView"]), (ident, 1, "notLoaded")
            )
        m.allowlist = frozenset({"fixture"})
        with self.assertRaises(Conflict):
            await service.start_remote(cwd, authorize=lambda: None, before_send=self.fail)
        self.assertEqual(m.rpc.call.await_count, 6)

    async def test_catalog_pages_filter_children_and_revalidate_a_disappeared_directory(self):
        m = SessionManager()
        m.connected = m.synchronized = True
        m.rpc = AsyncMock()
        extra = []

        async def call(method, params):
            self.assertEqual(method, "thread/list")
            self.assertTrue(params["currentAccountOnly"])
            self.assertFalse(params["archived"])
            self.assertTrue(params["useStateDbOnly"])
            if "cwd" in params or params.get("cursor") == "next":
                return {"data": extra, "nextCursor": None}
            return {
                "data": [
                    dict(metadata("saved"), cwd="/fixture/saved"),
                    dict(metadata("child"), cwd="/fixture/child", parentThreadId="saved"),
                    dict(metadata("temporary"), cwd="/fixture/temp", ephemeral=True),
                ],
                "nextCursor": "next",
            }

        m.rpc.call.side_effect = call
        first = await m.saved_threads(None, "")
        self.assertEqual([row["cwd"] for row in first["threads"]], ["/fixture/saved"])
        extra.append(dict(metadata("new"), cwd="/fixture/later"))
        second = await m.saved_threads(first["nextCursor"], "")
        self.assertEqual([row["cwd"] for row in second["threads"]], ["/fixture/later"])
        extra.clear()
        with self.assertRaises(Conflict):
            await Workspaces(m).start_remote(
                second["threads"][0]["cwd"], authorize=lambda: None, before_send=self.fail
            )
        self.assertFalse(m.states)
        self.assertTrue(all(c.args[0] == "thread/list" for c in m.rpc.call.await_args_list))


class ReleaseTests(unittest.TestCase):
    def test_binary_unit_scope(self):
        root = Path(__file__).resolve().parents[1]
        unit = (root / "examples/linux/codex-rc.service").read_text()
        self.assertIn("ExecStart=%h/.local/bin/codex-rc -c", unit)
        self.assertNotIn("-m codex_rc", unit)
        self.assertNotIn("frpc", unit)
        self.assertNotIn("app-server", unit)


class CacheBudgetTests(unittest.TestCase):
    def test_history_budget_keeps_newest_and_evicts_oldest(self):
        from codex_rc.domain import ThreadState, MAX_THREAD_BYTES, json_bytes

        state = ThreadState("fixture", {"id": "fixture"})
        for turn in range(24):
            state.absorb_turn(
                {
                    "id": f"turn-{turn}",
                    "status": "completed",
                    "items": [{"id": str(i), "type": "agentMessage", "text": "x" * 30000} for i in range(8)],
                }
            )
        self.assertNotIn("turn-0", state.turns)
        self.assertIn("turn-23", state.turns)
        self.assertEqual(MAX_THREAD_BYTES, 2 * 1024 * 1024)
        self.assertLessEqual(json_bytes(state.turns), MAX_THREAD_BYTES)


class ContextUsageTests(unittest.TestCase):
    def test_cli_context_remaining_baseline(self):
        from codex_rc.domain import context_remaining

        self.assertIsNone(context_remaining(None))
        self.assertEqual(
            context_remaining({"modelContextWindow": 100000, "last": {"totalTokens": 12000}}), 100
        )
        self.assertEqual(
            context_remaining({"modelContextWindow": 100000, "last": {"totalTokens": 56000}}), 50
        )
        self.assertEqual(
            context_remaining({"modelContextWindow": 100000, "last": {"totalTokens": 120000}}), 0
        )
