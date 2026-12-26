"""A live message can reach the browser before the persisted image row."""

import asyncio
from base64 import b64encode
from io import BytesIO
import unittest
from unittest.mock import AsyncMock, call, patch

from PIL import Image

from codex_rc.sessions import Conflict, SessionManager, ThreadState
from test_sessions import T, metadata


class LiveImageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = SessionManager()
        self.manager.connected = True
        self.manager.rpc = AsyncMock()
        self.read = self.manager.rpc.call
        self.state = self.manager.states[T] = ThreadState(T, metadata())
        stream = BytesIO()
        Image.new("RGB", (16, 8), "white").save(stream, format="PNG")
        url = "data:image/png;base64," + b64encode(stream.getvalue()).decode()
        self.photo = {"id": "photo", "type": "userMessage", "content": [{"type": "image", "url": url}]}
        self.state.absorb_turn({"id": "turn", "status": "inProgress", "items": [self.photo]})
        self.row = {"turnId": "turn", "item": self.photo}
        self.read.return_value = {"data": []}

    def preview(self, *, item="photo", field="images"):
        return self.manager.history.item_content(T, "turn", item, field, 0)

    async def test_live_image_read_retries_only_the_exact_empty_row(self):
        self.read.side_effect = [{"data": []}, {"data": []}, {"data": [self.row]}]
        preview = await self.preview()
        self.assertTrue(preview["images"][0].startswith("data:image/jpeg;base64,"))
        request = call("thread/items/read", {"threadId": T, "turnId": "turn", "itemIds": ["photo"]})
        self.assertEqual(self.read.await_args_list, [request] * 3)

    async def test_unrelated_or_missing_rows_are_bounded(self):
        with patch("codex_rc.session_history.asyncio.sleep", new_callable=AsyncMock):
            with self.assertRaises(KeyError):
                await self.preview()
            self.assertEqual(self.read.await_count, 3)
            self.read.reset_mock()
            with self.assertRaises(KeyError):
                await self.preview(item="other")
            with self.assertRaises(KeyError):
                await self.preview(field="text")
            self.read.return_value = {"data": [dict(self.row, turnId="other")]}
            with self.assertRaises(KeyError):
                await self.preview()
            self.assertEqual(self.read.await_count, 3)

    async def test_epoch_change_stops_follow_up(self):
        async def reconnect(delay):
            self.manager.epoch = "changed"

        with patch("codex_rc.session_history.asyncio.sleep", reconnect), self.assertRaises(Conflict):
            await self.preview()
        self.read.assert_awaited_once()

    async def test_cancel_stops_follow_up(self):
        sent = asyncio.Event()

        async def empty(*args):
            sent.set()
            return {"data": []}

        self.read.side_effect = empty
        task = asyncio.create_task(self.preview())
        await asyncio.wait_for(sent.wait(), timeout=1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.read.assert_awaited_once()
