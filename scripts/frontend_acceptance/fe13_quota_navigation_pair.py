"""H064 after an interrupted body with a live or disconnected event socket."""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import runtime_pair_targets
from plan_target import PlanTarget
from single_target import run


class QuotaTarget(PlanTarget):
    def __init__(self, home, case):
        super().__init__(home)
        self.sequence = ("cut",) if case == "body" else ()
        self.cut = asyncio.Event()
        self.reads = 0
        self.truncated = 0
        self.cancelled = 0

    async def advance(self, step):
        assert step == "cut" and self.reads == 1
        self.cut.set()

    def verify(self, mode):
        self.verify_reads()
        assert mode == "python" and self.reads == 2 and self.truncated == 1
        assert self.cancelled == int(not self.sequence)
        assert 1 <= len(self.calls("account/rateLimits/read")) <= 2

    def gate(self):
        serve = runtime_pair_targets.serve

        def wrap(app, listener, cert, key):
            assert listener.getsockname()[0] == "127.0.0.1"

            async def controlled(scope, receive, send):
                if scope["type"] != "http" or scope["method"] != "GET":
                    return await app(scope, receive, send)
                path = scope["path"]
                if path == "/" and self.reads and not self.cut.is_set() and not self.sequence:
                    self.cut.set()
                    await asyncio.sleep(0.95)
                    await send({"type": "http.response.start", "status": 204, "headers": []})
                    await send({"type": "http.response.body", "body": b""})
                    self.cancelled += 1
                    return
                if not path.endswith("/limits"):
                    return await app(scope, receive, send)
                self.reads += 1
                if self.reads != 1:
                    return await app(scope, receive, send)

                payload = bytearray()

                async def partial(message):
                    if message["type"] == "http.response.start":
                        assert message["status"] == 200 and not self.cut.is_set()
                        return await send(message)
                    assert message["type"] == "http.response.body"
                    payload.extend(message.get("body", b""))
                    if message.get("more_body"):
                        return
                    assert 1 < len(payload) < 65536 and not self.cut.is_set()
                    await send(dict(message, body=bytes(payload[:-1]), more_body=True))
                    await asyncio.wait_for(self.cut.wait(), timeout=9)
                    await asyncio.sleep(0.06)
                    self.truncated += 1

                return await app(scope, receive, partial)

            return serve(controlled, listener, cert, key)

        return patch.object(runtime_pair_targets, "serve", wrap)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=["body", "steady", "reconnect"], required=True)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    output = StringIO()
    passed = False
    with TemporaryDirectory(prefix="q-") as directory:
        home = Path(directory)
        target = QuotaTarget(home / "alpha", args.case)
        marks = home / "marks.json"
        try:
            with (
                target.gate(),
                patch.dict(os.environ, RC_QUOTA=args.case, RC_QUOTA_MARKS=str(marks)),
                redirect_stdout(output),
            ):
                asyncio.run(run(home, None, args.narrow, lambda _: target, "fe13_quota_navigation_pair.mjs"))
            passed = True
        finally:
            if output.getvalue():
                data = json.loads(output.getvalue())
                if not passed:
                    data.setdefault("failed", "native")
                counts = json.loads(marks.read_text()) if marks.is_file() else {}
                assert all(type(n) is int and n >= 0 for n in counts.values())
                counts.update(
                    held=target.truncated,
                    cancelled=target.cancelled,
                    serviceReads=target.reads,
                    nativeReads=len(target.calls("account/rateLimits/read")),
                )
                print(json.dumps(dict(data, case=args.case, events=counts), ensure_ascii=False))


if __name__ == "__main__":
    main()
