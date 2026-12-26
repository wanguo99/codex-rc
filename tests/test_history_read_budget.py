"""Measure serialized synthetic output reads without a live daemon or session."""

import json
import time
import tracemalloc
import unittest

from codex_rc.domain import MAX_TEXT, ThreadState
from codex_rc.session_history import SessionHistory
from codex_rc.sessions import ReadScope


class OutputReads(unittest.IsolatedAsyncioTestCase):
    async def test_output_projection_budget(self):
        output = "示例🙂x" * (MAX_TEXT + 1)
        item = {"id": "cmd", "type": "commandExecution", "aggregatedOutput": output}
        wire = json.dumps({"data": [{"turnId": "turn", "item": item}]}, ensure_ascii=False).encode()
        calls = []
        checks = []

        class Manager:
            async def read_scope(self, ident, *, archived):
                checks.append((ident, archived))
                return ReadScope(ThreadState(ident, {}), "fixture", len(checks), False)

            def validate_read(self, scope):
                if scope.removed_at != len(checks) or scope.state.id != checks[-1][0]:
                    raise AssertionError("stale scope")

            def ensure_connected(self):
                return self

            async def call(self, method, params):
                calls.append((method, params))
                return json.loads(wire)

        history = SessionHistory(Manager())
        offset = 0
        pages = response_bytes = 0
        started = time.perf_counter()
        tracing = tracemalloc.is_tracing()
        if not tracing:
            tracemalloc.start()
        try:
            while offset is not None:
                page = await history.item_content("thread", "turn", "cmd", "output", offset)
                self.assertEqual(page["text"], output[offset : offset + MAX_TEXT])
                self.assertEqual(page["totalLength"], len(output))
                response_bytes += len(json.dumps(page, ensure_ascii=False).encode())
                pages += 1
                end = offset + len(page["text"])
                self.assertEqual(page["nextOffset"], end if end < len(output) else None)
                offset = page["nextOffset"]
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            if not tracing:
                tracemalloc.stop()
        self.assertEqual(pages, 5)
        self.assertEqual(checks, [("thread", False)] * pages)
        params = {"threadId": "thread", "turnId": "turn", "itemIds": ["cmd"]}
        self.assertEqual(calls, [("thread/items/read", params)] * pages)
        if __name__ == "__main__":
            print(
                dict(
                    pages=pages,
                    rpc=len(calls),
                    native_bytes=len(wire) * len(calls),
                    page_bytes=response_bytes,
                    peak=peak,
                    elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
                )
            )


if __name__ == "__main__":
    unittest.main()
