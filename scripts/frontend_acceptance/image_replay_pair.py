"""Only synthetic raster inputs and read-only history. Never submit a turn."""

from base64 import b64encode
from io import BytesIO
from time import monotonic

from PIL import Image

from delivery_pair import Delivery
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single
from task_fixture_pair import READS


def png(width, height):
    stream = BytesIO()
    Image.new("RGB", (width, height), "green").save(stream, format="PNG")
    return {"type": "image", "url": "data:image/png;base64," + b64encode(stream.getvalue()).decode()}


class Images(Delivery):
    def __init__(self, root):
        super().__init__(root)
        self.photo = {
            "type": "userMessage",
            "id": "photo",
            # Avoid the separate attachment-time lookup for a missing message timestamp.
            "startedAtMs": 1_720_000_000_000,
            "content": [{"type": "text", "text": "sample pictures"}, png(2048, 128), png(64, 32)],
        }
        self.items = [self.photo]
        self.times = []

    async def reply(self, ws, method, params):
        if method == "thread/items/read":
            self.times.append(monotonic())
            n = len(self.times)
            if n < 3:
                return {"data": []}
            item = self.photo
            if n == 3:
                item = {
                    **item,
                    "content": [*item["content"][:2], {"type": "image", "url": "data:image/png;base64,AAAA"}],
                }
            if n == 7:
                item = {**item, "id": "other-photo"}
            return {"data": [{"turnId": TURN, "item": item}]}
        if method == "thread/items/list":
            assert params.get("turnId", TURN) == TURN
            return {"data": [{"turnId": TURN, "item": self.photo}]}
        if method == "thread/turns/list":
            return {"data": [{"id": TURN, "status": "completed", "items": [self.photo], "itemsView": "full"}]}
        return await super().reply(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None and not self.failed
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(frame.get("method") in READS | {"thread/items/read"} for frame in self.frames)
        expected = {"threadId": ACTIVE, "turnId": TURN, "itemIds": ["photo"]}
        assert self.calls("thread/items/read") == [expected] * (8 if mode == "python" else 0)
        if mode == "python":
            assert self.times[1] - self.times[0] >= 0.145
            assert self.times[2] - self.times[1] >= 0.395


if __name__ == "__main__":
    run_single(Images, "image_replay_pair.mjs", __doc__)
