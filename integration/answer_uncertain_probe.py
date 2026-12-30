"""A only. Reject the first synthetic answer at the daemon and accept an explicit later answer."""

from base64 import urlsafe_b64encode
import json
import os
import sys
from unittest.mock import patch
from uuid import UUID

from interaction_async_answers_pair import AnswerTarget
from interaction_pair import READS
from rust_fixture import TURN
from single_target import run_single


class AnswerUncertain(AnswerTarget):
    def __init__(self, home):
        super().__init__(home, inline=False, rust=False)
        # Reuse the first real two-client question from the pinned fixture, including
        # native envelope validation. Never issue a second question for the retry.
        self.names = self.names[:1]
        self.expected = self.expected[:1] * 2
        self.sequence = (
            "ready",
            self.names[0],
            "unknown",
            "repeat",
            "conflict",
            "reconnect",
            "cancel",
            "review",
            "released",
            "retry",
            "finish",
        )

    async def handle(self, ws):
        class Wire:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    frame = json.loads(raw)
                    if frame.get("method") != "turn/steer":
                        yield raw
                        continue
                    # Only the already-running synthetic question can be answered.
                    # The actual Python service owns every HTTP response and receipt.
                    self.frames.append(frame)
                    pos = len(self.operations)
                    if pos >= 2 or self.steps[-1:] != [("W18-363", "released")[pos]]:
                        self.errors.append("unexpected steer")
                        return
                    self.operations.append(frame["params"]["clientUserMessageId"])
                    self.verify_messages()
                    if pos == 0:
                        answer = {"error": {"code": -32602, "message": "synthetic answer declined"}}
                    else:
                        answer = {"result": {"turnId": TURN}}
                    await ws.send(json.dumps({"id": frame["id"], **answer}))

        await super().handle(Wire())

    def count(self, label):
        self.verify_messages()
        assert not self.responses and not self.errors
        n = len(self.operations)
        assert n == (2 if label in ("retry", "finish", "verified") else 1)
        print("ANSWER " + json.dumps({"step": label, "steers": n}), flush=True)

    async def stage(self, action):
        if len(self.steps) < 2:
            assert not self.operations
            await super().stage(action)
            return
        label = self.sequence[len(self.steps)]
        if label in ("unknown", "retry"):
            # The private pipe binds each HTTP operation to its native frame.
            token = urlsafe_b64encode(UUID(self.operations[-1]).bytes).decode().rstrip("=")
            assert action == "op-" + token
        else:
            assert action == label
        assert self.clients and self.pending is None
        self.count(label)
        self.steps.append(label)

    def verify(self, mode):
        assert mode == "python" and self.running and len(self.operations) == 2
        with patch("interaction_pair.READS", READS | {"turn/steer"}):
            self.verify_exchange(self.sequence, [])
        self.count("verified")


if __name__ == "__main__":
    if (
        not __debug__
        or not os.geteuid()
        or os.environ["HOME"] != "/r"
        or sys.argv[1:] not in ([], ["--narrow"])
    ):
        raise SystemExit("Only the isolated A runner is supported")
    run_single(AnswerUncertain, "answer_uncertain_pair.mjs", __doc__)
