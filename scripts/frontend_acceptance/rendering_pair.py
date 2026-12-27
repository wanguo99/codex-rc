"""Exercise the actual transcript projection with passive synthetic markup and a local test thumbnail."""

from base64 import b64encode
from io import BytesIO

from PIL import Image
from rust_fixture import ACTIVE, TURN
from single_target import run_single
from transcript_pair import ReaderTarget

MARKUP = """# Fixture

**Strong** *emphasis* ~~removed~~ and $x+1$

<em>literal</em> ![alt](https://example.invalid/never.png) [link](https://example.invalid/)

~~~python
print(12)
~~~

| A | B | C | D | E | F | G | H | I | J | K | L |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 0 | 1 | 2 |

~~~mermaid
flowchart LR
A --> B
~~~
"""


class RenderingTarget(ReaderTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False
        image = BytesIO()
        Image.new("RGB", (16, 8), "white").save(image, format="PNG")
        self.url = "data:image/png;base64," + b64encode(image.getvalue()).decode()
        self.items = {
            "answer": {"id": "answer", "type": "agentMessage", "text": MARKUP},
            "photo": {
                "id": "photo",
                "type": "userMessage",
                "content": [{"type": "text", "text": "caption"}, {"type": "image"}],
            },
            "essay": {
                "id": "essay",
                "type": "userMessage",
                "content": [{"type": "text", "text": "excerpt " * 7500 + "final text"}],
            },
        }

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            assert params.get("deferImages") and params["sortDirection"] == "desc"
            return {"data": [{"turnId": TURN, "item": item} for item in self.items.values()]}
        if method == "thread/items/read":
            (ident,) = params["itemIds"]
            item = self.items[ident]
            if ident == "photo":
                item = {**item, "content": [item["content"][0], {"type": "image", "url": self.url}]}
            return {"data": [{"turnId": TURN, "item": item}]}
        return await super().rpc(ws, method, params)

    def expected_reads(self, mode):
        return ["photo", "essay", "essay", "essay"] if mode == "python" else []


if __name__ == "__main__":
    run_single(RenderingTarget, "rendering_pair.mjs", __doc__)
