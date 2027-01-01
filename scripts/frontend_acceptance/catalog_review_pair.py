"""One inconclusive synthetic rename, then read back only the original receipt."""

import json

from catalog_manage_pair import MenuTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import READS


class ReviewTarget(MenuTarget):
    async def handle(self, ws):
        class Wire:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    f = json.loads(raw)
                    if f.get("method") == "thread/name/set" and f.get("params") == {
                        "threadId": SAVED,
                        "name": "declined sample",
                    }:
                        self.frames.append(f)
                        await ws.send(
                            json.dumps(
                                {
                                    "id": f["id"],
                                    "error": {"code": -32602, "message": "synthetic title rejected"},
                                }
                            )
                        )
                    else:
                        yield raw

        await super().handle(Wire())

    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected and not self.renamed
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert not {f.get("method") for f in self.frames} - READS - {"thread/name/set", "thread/unsubscribe"}
        assert self.calls("thread/name/set") == (
            [{"threadId": SAVED, "name": "declined sample"}] if current else []
        )


if __name__ == "__main__":
    run_single(ReviewTarget, "catalog_review_pair.mjs", __doc__)
