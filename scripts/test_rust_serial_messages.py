"""P2-03 / P3. Ordered messages from two devices on one synthetic native connection."""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic
from uuid import uuid4

from rust_cli import free_port
from rust_contract import checked, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_admission import Host, Target, refused
from test_rust_intent import conflict, hidden


class Wire(Host):
    def __init__(self, root):
        super().__init__(root)
        self.current = {}
        self.variant = ""

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.current:
            row["status"] = dict(type="active", activeFlags=[])
        return row

    async def rpc(self, ws, method, params):
        if method == "turn/start":
            ident = params["threadId"]
            if self.variant == "unknown":
                # A successful envelope without the native turn proves no outcome.
                return {}
            running = self.variant not in ("finished", "finished_mode")
            turn = "native-" + str(len(self.calls(method)))
            if running:
                self.current[ident] = turn
            return {"turn": dict(id=turn, status="inProgress" if running else "completed", items=[])}
        if method == "turn/steer":
            ident = params["threadId"]
            return {"turnId": self.current[ident]}
        return await super().rpc(ws, method, params)

    def writes(self, index):
        return [
            (frame["method"], frame["params"])
            for frame in self.frames
            if frame.get("method") in ("turn/start", "turn/steer")
            and frame["params"]["threadId"] == self.threads[index]
        ]


class Lane(Target):
    async def control(self, client, index=0):
        return success(await client.get(self.thread(index) + "/control"))

    async def intent(self, client, text, index=0):
        state = await self.control(client, index)
        check(state["serialMessages"] and len(state["inputVersion"]) == 64, "ordered messages unavailable")
        return self.body(
            text=text,
            followCurrent=True,
            inputVersion=state["inputVersion"],
            expectedTurnId=state["thread"]["activeTurnId"],
        )

    async def mode(self, name):
        params = dict(model="fixture", reasoning_effort="high", developer_instructions=None)
        settings = dict(model="fixture", effort="high", collaborationMode=dict(mode=name, settings=params))
        await self.host.emit(
            "thread/settings/updated", threadId=self.host.threads[0], threadSettings=settings
        )

        async def visible():
            return (await self.control(self.client))["thread"]["collaborationMode"] == name

        await eventually(visible)

    async def external(self):
        thread = self.host.threads[0]
        self.host.current[thread] = "external"
        await self.host.emit(
            "turn/started", threadId=thread, turn=dict(id="external", status="inProgress", items=[])
        )

        async def observed():
            return (await self.control(self.client))["thread"]["activeTurnId"] == "external"

        await eventually(observed)

    @asynccontextmanager
    async def queue(self, peer, leader, waiting, method="turn/start"):
        """Withhold only one native reply. Other RPCs and HTTPS requests still run."""
        self.host.variant = self.case
        tasks = []
        try:
            async with self.host.hold(method, [self.message(0, leader)]) as first:
                self.host.pause = None
                for body in waiting:
                    sent = asyncio.Event()

                    async def trace(event, info, signal=sent):
                        if event.endswith("send_request_body.complete"):
                            signal.set()

                    request = peer.build_request(
                        "POST", self.thread(0) + "/messages", json=body, extensions={"trace": trace}
                    )
                    task = asyncio.create_task(peer.send(request))
                    tasks.append(task)
                    await asyncio.wait_for(sent.wait(), 3)
                    # A second HTTP round trip observes only the leader's durable admission.
                    record = await self.client.get(self.record(body))
                    if body["operationId"] == leader["operationId"]:
                        state(record, "submitting")
                    else:
                        hidden(record)
                        check(self.row(body) is None, "queued item already admitted")
                    check(not task.done(), "message not waiting for predecessor")
                yield first[0], tasks
        finally:
            await asyncio.gather(*tasks, return_exceptions=True)


def state(response, expected):
    value = success(response)
    check(value["state"] == expected, ("receipt", expected, value["state"]))
    return value


async def overlap(t, peer):
    case = t.case
    path = t.thread(0) + "/messages"
    if case in ("follow", "mode", "finished_mode"):
        await t.mode("plan")
    if case == "external":
        await t.external()
    left = await t.intent(t.client, "first")
    right = await t.intent(peer, "second")
    check(right["inputVersion"] != left["inputVersion"], "unscoped device version")
    if case == "foreign":
        refused(await peer.post(path, json=dict(right, inputVersion=None)), "INVALID_REQUEST", 422)
        right["inputVersion"] = left["inputVersion"]
    method = "turn/steer" if case == "external" else "turn/start"
    async with t.queue(peer, left, [right], method) as (first, waiting):
        if case in ("mode", "finished_mode"):
            await t.mode("default")
        if case == "follow":
            await t.mode("plan")
        if case == "external":
            thread = t.host.threads[0]
            t.host.current[thread] = "replacement"
            await t.host.emit(
                "turn/started", threadId=thread, turn=dict(id="replacement", status="inProgress", items=[])
            )

            async def observed():
                return (await t.control(peer))["thread"]["activeTurnId"] == "replacement"

            await eventually(observed)
        check(not first.done() and not waiting[0].done(), "order broken")
    writes = t.host.writes(0)
    state(first.result(), "unknown" if case == "unknown" else "confirmed")
    if case == "unknown":
        refused(waiting[0].result(), "WRITE_REJECTED")
        check(len(writes) == 1 and t.row(right) is None, "unknown predecessor dispatched successor")
        return
    accepted = case in ("follow", "finished")
    result = state(waiting[0].result(), "confirmed" if accepted else "rejected")
    check(success(await peer.post(path, json=right)) == result, "changed replay")
    check(success(await t.client.post(path, json=right)) == result, "peer replay")
    conflict(await peer.post(path, json=dict(right, followCurrent=False)))
    check(writes == t.host.writes(0) and len(writes) == 1 + accepted, "duplicate native dispatch")
    for (_, params), body in zip(writes, (left, right)):
        check(
            params["clientUserMessageId"] == body["operationId"]
            and params["input"][0]["text"] == body["text"],
            "changed original message",
        )
    if accepted:
        check(t.row(right)["actor_device"] == peer.headers["X-RC-Device"], "lost submitting device")
        check(
            writes[1][0] == ("turn/start" if case == "finished" else "turn/steer"), "wrong successor dispatch"
        )
        if case == "follow":
            check(
                writes[1][1]["expectedTurnId"] == t.host.current[t.host.threads[0]],
                "adopted wrong predecessor",
            )
        # After the predecessor leaves the lane, a copied old snapshot is stale.
        state(await peer.post(path, json=dict(right, operationId=str(uuid4()))), "rejected")
        check(writes == t.host.writes(0), "non-overlap adopted a predecessor")


async def duplicate(t, peer):
    await t.mode("plan")
    update = dict(await t.intent(t.client, "update"), followCurrent=False)
    await t.mode("default")
    state(await t.message(0, update), "rejected")
    check(not t.host.writes(0), "plan update followed a changed mode")
    first = await t.intent(t.client, "one intent")
    async with t.queue(peer, first, [first]) as (leader, pending):
        check(len(t.host.writes(0)) == 1, "duplicate dispatched while pending")
    receipt = state(leader.result(), "confirmed")
    check(
        success(pending[0].result()) == receipt and len(t.host.writes(0)) == 1,
        "concurrent retry did not reuse receipt",
    )
    check(t.row(first)["actor_device"] == t.client.headers["X-RC-Device"], "duplicate replaced actor")


async def pressure(t, peer):
    path = t.thread(0) + "/messages"
    state(await t.resume(1, t.body()), "confirmed")
    left = await t.intent(t.client, "leader")
    waiting = [await t.intent(peer, str(i)) for i in range(3)]
    excess = await t.intent(peer, "fifth")
    independent = await t.intent(peer, "independent", 1)
    async with t.queue(peer, left, waiting) as (first, pending):
        refused(await asyncio.wait_for(peer.post(path, json=excess), 3), "WRITE_BUSY", 429)
        check(t.row(excess) is None and not any(p.done() for p in pending), "lane capacity")
        state(await asyncio.wait_for(peer.post(t.thread(1) + "/messages", json=independent), 3), "confirmed")
        check(not first.done() and len(t.host.writes(1)) == 1, "other thread blocked")
    for task in [first, *pending]:
        state(task.result(), "confirmed")
    check(
        [p["clientUserMessageId"] for _, p in t.host.writes(0)]
        == [body["operationId"] for body in (left, *waiting)],
        "FIFO order",
    )
    state(await peer.post(path, json=await t.intent(peer, "released")), "confirmed")
    check(len(t.host.writes(0)) == 5 and t.row(excess) is None, "released lane or late replay")


async def timeout(t, peer):
    left = await t.intent(t.client, "leader")
    right = await t.intent(peer, "timeout")
    before = monotonic()
    async with t.queue(peer, left, [right]) as (first, pending):
        refused(await asyncio.wait_for(pending[0], 13), "WRITE_BUSY", 429)
        check(monotonic() - before >= 9.8 and not first.done(), "queue wait duration")
    state(first.result(), "confirmed")
    check(t.row(right) is None and len(t.host.writes(0)) == 1, "late admission")


CASES = {
    name: overlap
    for name in ("follow", "finished", "mode", "finished_mode", "foreign", "external", "unknown")
}
CASES.update(duplicate=duplicate, pressure=pressure, timeout=timeout)


async def run(root, binary, dist, case):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Wire(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            server as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db,
        ):
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as client:
                secret = secrets.token_urlsafe(24)
                await rotate(client, initial, secret)
                async with login(url, cert.parent, secret) as peer:
                    link = success(await client.post(ENROLL, json=host.enrollment(False)))
                    t = Lane(client, host, db, link)
                    t.case = case
                    state(await t.resume(0, t.body()), "confirmed")
                    await CASES[case](t, peer)
                    check(
                        not host.calls("turn/interrupt") and not host.unexpected and not host.responses,
                        "unexpected native side effect",
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, action="append")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--python-only", action="store_true")
    modes.add_argument("--candidate-only", action="store_true")
    args = parser.parse_args()
    if not args.python_only and not args.binary:
        parser.error("candidate binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    for binary in binaries:
        checked.clear()
        for case in args.case or CASES:
            print("Rust" if binary else "Python", case, flush=True)
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
            print("PASS", case, flush=True)
        finish()
        print("operations", sorted(checked))
