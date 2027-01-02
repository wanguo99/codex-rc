"""Read two long passages and recover a partially available thumbnail in one synthetic session."""

from rendering_pair import RenderingTarget
from rust_fixture import TURN
from single_target import run_single


class SegmentTarget(RenderingTarget):
    def __init__(self, home):
        super().__init__(home)
        self.items["answer"]["text"] = "A" + "chunk " * 10000 + "end"
        self.items["photo"]["content"].append({"type": "image"})
        # Keep both attachment slots in the initial viewport, including on touch.
        self.items = {key: self.items[key] for key in ("photo", "answer", "essay")}

    async def rpc(self, ws, method, params):
        if method == "thread/items/read":
            (ident,) = params["itemIds"]
            occurrence = self.calls(method).count(params)
            if ident == "photo":
                text = self.items[ident]["content"][0]
                valid = {"type": "image", "url": self.url}
                item = {
                    **self.items[ident],
                    "content": [text, valid, valid if occurrence > 1 else {"type": "image"}],
                }
                return {"data": [{"turnId": TURN, "item": item}]}
            if ident == "answer" and occurrence == 2:
                return {"data": []}
        return await super().rpc(ws, method, params)

    def expected_reads(self, mode):
        return ["photo"] * 2 + ["answer"] * 4 + ["essay"] * 3 if mode == "python" else []


if __name__ == "__main__":
    run_single(SegmentTarget, "message_segments_pair.mjs", __doc__)
