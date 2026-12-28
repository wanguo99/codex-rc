"""Verify native answer IDs and values for each explicit single or batch confirmation."""

import argparse
import asyncio
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from interaction_pair import InteractionTarget
from rust_fixture import question
from single_target import run


def answers(inline):
    start = 370 if inline else 356
    for i in range(start, start + 7):
        yield i, "choice" if i < start + 3 else "text", "First"
    for i in range(4):
        yield (910 if inline else 878) + i, "text", None
        yield (934 if inline else 902) + i, "choice", "Second"
        yield (938 if inline else 906) + i, "choice", "First"
    if inline:
        for i in range(420, 424):
            yield i, "batch", "Second"


def build(number, kind, choice):
    item = question()
    name = f"W18-{number}"
    item["id"] = name
    item["params"]["itemId"] = name
    first = item["params"]["questions"][0]
    text = f"  reply {name}  "
    response = {}
    if kind != "text":
        response["value"] = {"answers": [choice]}
    if kind != "choice":
        free = dict(first, id="note", isOther=True, options=[], header="Note", question="Add a note?")
        if kind == "batch":
            item["params"]["questions"].append(free)
        else:
            item["params"]["questions"] = [free]
        response["note"] = {"answers": [text]}
    return item, {"id": name, "result": {"answers": response}}


class AnswerTarget(InteractionTarget):
    def __init__(self, home):
        super().__init__(home)
        self.cases = [build(*case) for case in answers(os.environ["RC_TEST_ANSWER_PANEL"] == "inline")]
        self.sequence = ("ready", *(s for item, _ in self.cases for s in (item["id"], "next")), "final")
        self.expected = [reply for _, reply in self.cases]

    async def stage(self, action):
        assert action == self.sequence[len(self.steps)] and self.clients
        self.steps.append(action)
        count = self.steps.count("next")
        assert self.responses == self.expected[:count]
        if action == "ready":
            assert self.pending["id"] == 42
            await self.resolve()
        else:
            assert self.pending is None
            if action not in ("next", "final"):
                self.pending = self.cases[count][0]
                await self.broadcast(self.pending)

    def verify(self, mode):
        self.verify_exchange(self.sequence, self.expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--inline", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with (
        tempfile.TemporaryDirectory(prefix="fe7-answers-") as folder,
        patch.dict(os.environ, {"RC_TEST_ANSWER_PANEL": "inline" if args.inline else "dock"}),
    ):
        asyncio.run(run(Path(folder), binary, args.narrow, AnswerTarget, "interaction_answers_pair.mjs"))
