"""P2-05. Selected WSS streams may expose only verified, attached native state."""

import asyncio
from contextlib import asynccontextmanager
from functools import cache
import json
from unittest.mock import patch

from pydantic import TypeAdapter, ValidationError

from codex_rc import events
from rust_diff import ROOT, check
from rust_fixture import ACTIVE, SAVED, CHILD, TURN, eventually, success
from test_rust_active_catalog import FIRST, LAST, Directory, main


@cache
def event_model():
    # The outbound union is local to the reference schema exporter. Retain
    # its actual adapter in this test process, without touching either service.
    adapters = []

    def capture(annotation):
        model = TypeAdapter(annotation)
        adapters.append(model)
        return model

    with patch.object(events, "TypeAdapter", capture):
        generated = events.event_contract("v2")
    frozen = json.loads((ROOT / "docs/events-v2.json").read_text(encoding="utf-8"))
    for schema in (generated, frozen):
        # Python may intern a Literal with the same members in a different order.
        mode = schema["$defs"]["LiveCollaboration"]["properties"]["mode"]
        mode["anyOf"][0]["enum"].sort()
    check(len(adapters) == 1 and generated == frozen, "event contract differs from the checked-in schema")
    return adapters[0]


def validated(raw):
    frame = json.loads(raw)
    try:
        event_model().validate_python(frame, strict=True)
    except ValidationError as exc:
        failures = [(row["loc"], row["type"]) for row in exc.errors(include_input=False)]
        raise AssertionError(("v2 event", failures)) from None
    return frame


class Live(Directory):
    answer = "Initial"

    def meta(self, thread):
        meta = super().meta(thread)
        if thread == FIRST:
            meta["ephemeral"] = True
        return meta

    async def rpc(self, ws, method, params):
        if method == "thread/resume":
            ident = params["threadId"]
            text = self.answer if ident == ACTIVE else "Newly attached"
            item = dict(type="agentMessage", id="answer", text=text, startedAtMs=10000)
            turn = dict(id=TURN, status="inProgress", items=[item])
            return {"thread": self.meta(ident), "initialTurnsPage": {"data": [turn]}}
        return await super().rpc(ws, method, params)

    async def delta(self, text, thread=ACTIVE):
        await self.emit("item/agentMessage/delta", threadId=thread, turnId=TURN, itemId="answer", delta=text)

    async def item(self, ident, text, turn=TURN):
        await self.emit(
            "item/completed", turnId=turn, item={"type": "agentMessage", "id": ident, "text": text}
        )

    @asynccontextmanager
    async def stream(self):
        async with self.watchers() as ws:
            check(ws.subprotocol == "codex-rc-v2", "device channel")
            current = Stream(ws, self)
            hello = await current.read()
            check(
                hello["type"] == "targets.changed"
                and hello["targets"][current.target]["epoch"] == self.epoch,
                "initial epochs",
            )
            current.recovery = hello.get("transcriptRecoveryV1") is True
            yield current


class Stream:
    def __init__(self, ws, h):
        self.ws = ws
        self.target = h.base.split("/")[1]
        self.epoch = h.epoch
        self.subscription = 0
        self.recovery = False
        self.sequence = 0

    async def read(self):
        raw = await asyncio.wait_for(self.ws.recv(), 5)
        check(len(raw.encode()) <= 256 * 1024, "unbounded live frame")
        frame = validated(raw)
        check(frame["schemaVersion"] == 2, "event schema")
        return frame

    async def receive(self):
        async with asyncio.timeout(6):
            while True:
                frame = await self.read()
                if frame["type"] != "targets.changed":
                    return frame

    async def live(self, reset=False):
        frame = await self.receive()
        check(
            frame["type"] == "transcript.live"
            and frame["subscription"] == self.subscription
            and frame["targetId"] == self.target
            and frame["epoch"] == self.epoch
            and frame["threadId"] == self.thread,
            "unexpected selection",
        )
        check(frame["reset"] is reset, "incorrect text reset")
        return frame

    async def select(self, thread=ACTIVE, **options):
        self.subscription += 1
        self.thread = thread
        if options.get("transcriptRecoveryV1"):
            check(self.recovery, "missing transcriptRecoveryV1 advertisement")
        scope = dict(target=self.target, epoch=self.epoch, threadId=thread)
        await self.ws.send(
            json.dumps(
                dict(type="transcript.subscribe", subscription=self.subscription, scope=scope, **options)
            )
        )
        return await self.live(reset=True)

    async def quiet(self):
        await asyncio.sleep(0.3)
        self.sequence += 1
        await self.ws.send(json.dumps(dict(type="workbench.ping", sequence=self.sequence)))
        actual = await self.receive()
        check(
            actual == dict(type="workbench.pong", schemaVersion=2, sequence=self.sequence), "unsolicited body"
        )


def latest(frame):
    return frame["turns"][-1]["items"][-1]


async def scope(h):
    h.saved.update({FIRST, CHILD})
    h.loaded.update({FIRST, CHILD, LAST})
    await h.scan()
    async with h.stream() as channel:
        for thread in (SAVED, FIRST, CHILD, LAST):
            view = await channel.select(thread)
            check(view["turns"] == [] and "collaboration" not in view, "unauthorized snapshot")
            await h.delta("Not selected", thread=thread)
            await channel.quiet()
        check(latest(await channel.select())["text"] == h.answer, "verified baseline")
    check(h.attached() == [ACTIVE], "selection woke an unverified root")


async def pending(h):
    h.loaded.add(SAVED)
    async with h.hold("thread/resume", h.scan()) as scan:
        async with h.stream() as channel:
            old = await channel.select(SAVED)
            check(not old["turns"] and "collaboration" not in old, "published before resume succeeded")
            h.block = None
            await h.release()
            await scan
            ready = await channel.live(reset=True)
            check(
                latest(ready)["text"] == "Newly attached", "verified state did not replace empty projection"
            )
    check(h.attached() == sorted(h.loaded), "repeated native attachment")


async def abrupt(h):
    async def released():
        return success(await h.client.get("diagnostics"))["eventStreams"] == 0

    for _ in range(4):
        async with h.stream() as channel:
            await channel.select()
            check(not await released(), "missing watcher")
            channel.ws.transport.abort()
        await eventually(released)
    await h.delta(" still online")
    async with h.stream() as fresh:
        check(latest(await fresh.select())["text"] == "Initial still online", "lost shared native stream")
    await eventually(released)
    check(h.attached() == [ACTIVE], "socket closure interrupted native attachment")


if __name__ == "__main__":
    main({fn.__name__: fn for fn in (scope, pending, abrupt)}, Live)
