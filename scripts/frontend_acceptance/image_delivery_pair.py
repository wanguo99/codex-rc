"""Isolated synthetic PNG delivery and local preview retention. No real task."""

from base64 import b64decode
from io import BytesIO
from uuid import UUID

from PIL import Image

from delivery_pair import BEFORE, FIRST, LOST, Delivery
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single
from task_fixture_pair import READS


class Echoes(Delivery):
    def meta(self, thread):
        return {**super().meta(thread), "model": "paired-model"}

    async def reply(self, ws, method, params):
        if method == "model/list":
            return {
                "data": [
                    {"model": "paired-model", "id": "paired-model", "inputModalities": ["text", "image"]}
                ]
            }
        if method == "thread/items/list":
            turn = params.get("turnId", TURN if self.items else BEFORE)
            assert turn in (BEFORE, TURN)
            items = (
                self.items if turn == TURN else [{"type": "agentMessage", "id": "answer", "text": self.text}]
            )
            return {"data": [{"turnId": turn, "item": p} for p in reversed(items)][: params["limit"]]}
        if method == "thread/items/read":
            (key,) = params["itemIds"]
            item = next(r for r in self.items if r["id"] == key)
            # The first item is not in native storage yet. Nonempty wrong
            # IDs must fail the read without triggering any automatic retry.
            if key == "submitted-1":
                item = {**item, "id": "different"}
            return {"data": [{"turnId": TURN, "item": item}]}
        return await super().reply(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None and not self.failed
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        allowed = READS | {"thread/items/read", "model/list", "turn/start", "turn/steer"}
        assert all(f.get("method") in allowed for f in self.frames)
        steps = [f["method"] for f in self.frames if f.get("method", "").startswith("turn/")]
        assert self.running is (mode == "python")
        if mode == "rust":
            assert not self.items and not steps and not self.calls("thread/items/read")
            return
        assert steps == ["turn/start", "turn/steer"] and len(self.items) == 2
        seen = set()
        for index, (method, body) in enumerate(zip(steps, (FIRST, LOST), strict=True)):
            (p,) = self.calls(method)
            op = p["clientUserMessageId"]
            assert str(UUID(op)) == op and op not in seen
            seen.add(op)
            expected = {"threadId": ACTIVE, "clientUserMessageId": op, "input": p["input"]}
            if index:
                expected["expectedTurnId"] = TURN
            assert p == expected and self.items[index]["clientId"] == op
            text, image = p["input"]
            assert text == {"type": "text", "text": body}
            assert image["type"] == "image" and image["url"].startswith("data:image/jpeg;base64,")
            with Image.open(BytesIO(b64decode(image["url"].split(",")[1], validate=True))) as raster:
                assert raster.format == "JPEG" and raster.size == (1, 1)
                raster.load()
        assert self.calls("thread/items/read") == [
            {"threadId": ACTIVE, "turnId": TURN, "itemIds": ["submitted-" + str(number)]} for number in (1, 2)
        ]


if __name__ == "__main__":
    run_single(Echoes, "image_delivery_pair.mjs", __doc__)
