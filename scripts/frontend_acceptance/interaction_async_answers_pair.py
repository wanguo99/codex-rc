"""Trace asynchronous answers through H092 into one synthetic, already running turn.

Invoke once for the popup and again with --inline. Only the pinned, in-process
daemon records the expected envelopes. It never executes a command or opens a model.
"""

import argparse
import asyncio
from base64 import urlsafe_b64encode
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
from uuid import UUID

from codex_rc.async_questions import parse_replies
from interaction_pair import READS, InteractionTarget
from rust_fixture import ACTIVE, TURN
from single_target import run


def expected(name, pos):
    answer = ("First", "Second", "First")[pos] if pos < 3 else f"  typed  {name}  "
    return {
        "questionItemId": f'["request_user_input_async","{name}",0]',
        "question": f"Prompt {name}?",
        "answer": answer,
    }


class AnswerTarget(InteractionTarget):
    def __init__(self, home, inline, rust, *, require_answers=False):
        super().__init__(home)
        self.require_answers = require_answers
        blocked = rust and not self.require_answers
        first = 377 if inline else 363
        self.names = [f"W18-{i}" for i in range(first, first + (1 if blocked else 7))]
        self.expected = [] if blocked else [expected(name, pos) for pos, name in enumerate(self.names)]
        self.sequence = ("ready", *(item for name in self.names for item in (name, "checked")), "final")
        self.operations = []

    async def rpc(self, ws, method, params):
        if method != "turn/steer":
            return await super().rpc(ws, method, params)
        i = len(self.operations)
        if i >= len(self.expected) or self.steps[-1] != self.names[i]:
            self.errors.append("out-of-sequence synthetic response")
            return {}
        self.operations.append(params.get("clientUserMessageId"))
        # No delegate for this method. The final, out-of-band verification also
        # checks every wire input, including malformed frames or duplicate writes.
        return {"turnId": TURN}

    def verify_messages(self):
        messages = self.calls("turn/steer")
        assert len(messages) == len(self.operations) == len(set(self.operations))
        for i, params in enumerate(messages):
            assert set(params) == {"threadId", "expectedTurnId", "input", "clientUserMessageId"}
            assert params["threadId"] == ACTIVE and params["expectedTurnId"] == TURN
            assert params["clientUserMessageId"] == self.operations[i]
            (row,) = params["input"]
            assert set(row) == {"type", "text"} and row["type"] == "text"
            assert parse_replies(row["text"]) == [self.expected[i]]

    async def stage(self, action):
        step = self.sequence[len(self.steps)]
        assert self.clients and not self.responses
        if step == "checked" and self.expected:
            self.verify_messages()
            assert len(self.operations) == 1 + self.steps.count("checked")
            # Compare the wire UUID to the HTTP receipt over the private pipe.
            # It is never printed or included in the browser's report.
            token = urlsafe_b64encode(UUID(self.operations[-1]).bytes).decode().rstrip("=")
            assert action == "op-" + token
        else:
            assert action == step
        self.steps.append(step)
        if step == "ready":
            assert self.pending["id"] == 42
            await self.resolve()
            return
        assert self.pending is None
        if step in self.names:
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={
                    "type": "agentMessage",
                    "id": step,
                    "delivery": "async",
                    "text": "Synthetic prompt " + step,
                    "questions": [{"title": f"Prompt {step}?", "options": ["First", "Second"]}],
                },
            )

    def verify(self, mode):
        self.verify_messages()
        assert (
            len(self.operations)
            == len(self.expected)
            == (0 if mode == "rust" and not self.require_answers else 7)
        )
        with patch("interaction_pair.READS", READS | {"turn/steer"}):
            self.verify_exchange(self.sequence, [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--inline", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with (
        tempfile.TemporaryDirectory(prefix="fe7q-") as folder,
        patch.dict(os.environ, {"RC_TEST_SYNTHETIC_PANEL": "inline" if args.inline else "popup"}),
    ):

        def factory(home):
            return AnswerTarget(home, args.inline, bool(binary))

        asyncio.run(run(Path(folder), binary, args.narrow, factory, "interaction_async_answers_pair.mjs"))


if __name__ == "__main__":
    main()
