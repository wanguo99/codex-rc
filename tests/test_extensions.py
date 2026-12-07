import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from PIL import Image
from codex_rc.attachments import image_inputs
from codex_rc.sessions import SessionManager, Conflict
from codex_rc.rpc import RpcError
from codex_rc.workspaces import Workspaces
from codex_rc.cli import switch, unit_text


class ImageTests(unittest.TestCase):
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
    async def test_create_uses_catalog_cwd_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            m = SessionManager(Path("/unused"))
            m.connected = m.synchronized = True
            m.rpc = AsyncMock()
            m.rpc.call.return_value = {
                "thread": {
                    "id": "created",
                    "source": "cli",
                    "cwd": str(path.resolve()),
                    "status": {"type": "idle"},
                }
            }
            service = Workspaces(m, (path,))
            selected = (await service.catalog())["items"][0]
            ident = await service.start(selected["id"])
            self.assertEqual(ident, "created")
            self.assertTrue(m.states[ident].attached)
            self.assertIn(ident, m.created_here)
            m.rpc.call.assert_awaited_once_with("thread/start", {"cwd": str(path.resolve())})
            # Creating a thread does not materialize its history; opening it
            # must succeed without issuing a first message on the user's behalf.
            m.rpc.call.side_effect = [
                RpcError(-32601, "RPC error", reason="items_list_unavailable"),
                RpcError(-32600, "RPC error", reason="history_not_materialized"),
            ]
            self.assertEqual(
                await m.history.transcript(ident, None, 30, "messages"),
                {"turns": [], "nextCursor": None},
            )
            self.assertEqual(
                [call.args[0] for call in m.rpc.call.await_args_list],
                ["thread/start", "thread/items/list", "thread/turns/list"],
            )
            with self.assertRaises(Conflict):
                await service.start("unknown-catalog-id")
            m.allowlist = frozenset({"fixture"})
            self.assertEqual((await service.catalog())["items"], [])

    async def test_catalog_includes_saved_pages_and_refreshes_on_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live, saved, later = (root / name for name in ("live", "saved", "later"))
            for path in (live, saved, later):
                path.mkdir()
            m = SessionManager(Path("/unused"))
            m.connected = m.synchronized = True
            m.rpc = AsyncMock()
            from codex_rc.sessions import ThreadState

            m.states["live"] = ThreadState("live", {"id": "live", "cwd": str(live), "source": "cli"})
            m.verified.add("live")
            extra = []

            async def call(method, params):
                self.assertEqual(method, "thread/list")
                self.assertTrue(params["currentAccountOnly"])
                self.assertFalse(params["archived"])
                self.assertTrue(params["useStateDbOnly"])
                if params["cursor"] is None:
                    return {
                        "data": [
                            {"id": "saved", "cwd": str(saved), "source": "cli"},
                            {"id": "child", "cwd": str(later), "parentThreadId": "saved"},
                            {"id": "gone", "cwd": str(root / "missing")},
                        ],
                        "nextCursor": "next",
                    }
                return {"data": extra, "nextCursor": None}

            m.rpc.call.side_effect = call
            service = Workspaces(m)
            first = await service.catalog()
            self.assertTrue(first["complete"])
            self.assertEqual({x["cwd"] for x in first["items"]}, {str(live), str(saved)})
            extra.append({"id": "new", "cwd": str(later), "source": "cli"})
            second = await service.catalog()
            self.assertEqual({x["cwd"] for x in second["items"]}, {str(live), str(saved), str(later)})
            self.assertEqual(
                {x["cwd"] for x in (await Workspaces(m, (live,)).catalog())["items"]}, {str(live)}
            )
            awaitable_id = next(x["id"] for x in second["items"] if x["cwd"] == str(later))
            extra.clear()
            with self.assertRaises(Conflict):
                await service.start(awaitable_id)
            self.assertEqual(set(m.states), {"live"})
            self.assertTrue(all(c.args[0] == "thread/list" for c in m.rpc.call.await_args_list))


class ReleaseTests(unittest.TestCase):
    def test_atomic_release_pointer_and_unit_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = root / "releases/a"
            b = root / "releases/b"
            a.mkdir(parents=True)
            b.mkdir()
            (a / ".ready").write_text("a")
            (b / ".ready").write_text("b")
            self.assertIsNone(switch(root, a))
            self.assertEqual((root / "current").resolve(), a)
            self.assertEqual(switch(root, b), a)
            self.assertEqual((root / "previous").resolve(), a)
            switch(root, a)
            self.assertEqual((root / "current").resolve(), a)
            unit = unit_text(root)
            self.assertIn(f"WorkingDirectory={root}/current\n", unit)
            self.assertIn("-m codex_rc", unit)
            self.assertNotIn("frpc", unit)
            self.assertNotIn("app-server", unit)


class CacheBudgetTests(unittest.TestCase):
    def test_history_budget_keeps_newest_and_marks_truncation(self):
        from codex_rc.domain import ThreadState, MAX_THREAD_TEXT

        state = ThreadState("fixture", {"id": "fixture"})
        for turn in range(24):
            state.absorb_turn(
                {
                    "id": f"turn-{turn}",
                    "status": "completed",
                    "items": [{"id": str(i), "type": "agentMessage", "text": "x" * 30000} for i in range(8)],
                }
            )
        self.assertTrue(state.detail()["historyTruncated"])
        self.assertIn("turn-23", state.turns)
        total = sum(
            len(item.get("text", "")) + len(item.get("output", ""))
            for turn in state.turns.values()
            for item in turn["items"]
        )
        self.assertLessEqual(total, MAX_THREAD_TEXT)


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
