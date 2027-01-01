"""P0-03C. Observe read-only, pending and attached controls with one explicitly resumed thread."""

import argparse
import asyncio
import json
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SAVED, TURN, Fixture, login, success
from test_rust_accounts import rotate


class ControlFixture(Fixture):
    def __init__(self, root):
        super().__init__(root)
        self.running = False
        self.pending = None
        self.loaded.clear()
        self.saved = {SAVED}

    async def rpc(self, ws, method, params):
        # Python can open a separate read-only catalog client.
        if method == "initialize" and params["capabilities"] == {"experimentalApi": True}:
            return {"userAgent": "synthetic/1"}
        return await super().rpc(ws, method, params)


class Pending(ControlFixture):
    def __init__(self, root):
        super().__init__(root)
        self.held = asyncio.Queue()

    async def handle(self, ws):
        # Withhold exactly the resume response. Read-only RPCs still run on this channel.
        class Gate:
            def __aiter__(self):
                return ws.__aiter__()

            async def send(_, data):
                result = json.loads(data).get("result")
                if isinstance(result, dict) and "initialTurnsPage" in result:
                    await self.held.put((ws, data))
                else:
                    await ws.send(data)

        await super().handle(Gate())


class Quota(ControlFixture):
    def meta(self, thread):
        data = super().meta(thread)
        if thread in self.loaded:
            data.update(status={"type": "systemError"}, canAcceptDirectInput=True)
        return data

    async def rpc(self, ws, method, params):
        if method == "thread/turns/list":
            return {
                "data": [
                    {
                        "id": TURN,
                        "status": "failed",
                        "error": {"codexErrorInfo": "usageLimitExceeded"},
                        "itemsView": "notLoaded",
                        "items": [],
                    }
                ]
            }
        if method == "account/rateLimits/read":
            return {
                "rateLimitsByLimitId": {
                    "codex": {"secondary": {"usedPercent": 100}},
                    "other": {"primary": {"usedPercent": 4}},
                }
            }
        return await super().rpc(ws, method, params)


class Ordinary(Quota):
    async def rpc(self, ws, method, params):
        data = await super().rpc(ws, method, params)
        if method == "thread/turns/list":
            data["data"][0]["error"] = dict(codexErrorInfo="other", message="usageLimitExceeded")
        return data


class Changed(Quota):
    async def rpc(self, ws, method, params):
        if method == "account/rateLimits/read":
            await ws.send(
                json.dumps(
                    {
                        "method": "turn/started",
                        "params": {
                            "threadId": SAVED,
                            "turn": {"id": "external", "status": "inProgress", "items": []},
                        },
                    }
                )
            )
        return await super().rpc(ws, method, params)


async def quota(host, actor):
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    base = f"targets/{target['targetId']}/threads/{SAVED}"
    op = {"connectionEpoch": target["connectionEpoch"], "operationId": str(uuid4())}
    check(success(await actor.post(base + "/resume", json=op))["state"] == "confirmed", "quota attach")
    if isinstance(host, Ordinary):
        for _ in range(2):
            check(success(await actor.get(base + "/control"))["quotaRecovery"] is None, "untyped quota hint")
        check(not host.calls("account/rateLimits/read"), "display text triggered quota read")
        return
    if isinstance(host, Changed):
        view = success(await actor.get(base + "/control"))
        check(
            view.get("quotaRecovery") is None and view["thread"]["activeTurnId"] == "external",
            "obsolete in-flight hint",
        )
        check(not host.calls("turn/start") and not host.calls("turn/steer"), "implicit work")
        return
    for _ in range(2):
        view = success(await actor.get(base + "/control"))
        check(view.get("quotaRecovery") == "waiting", "missing quota hint")
    check(len(host.calls("account/rateLimits/read")) == 1, "quota cache")
    check(not host.calls("turn/start") and not host.calls("turn/steer"), "quota started work")


class Ready(Quota):
    expected = "ready"
    latest = TURN
    status = "failed"

    async def rpc(self, ws, method, params):
        if method == "account/rateLimits/read":
            return {"rateLimits": {"primary": {"usedPercent": 8.5}}}
        data = await super().rpc(ws, method, params)
        if method == "thread/turns/list":
            data["data"][0].update(id=self.latest, status=self.status)
        return data


class Unavailable(Ready):
    expected = "unavailable"

    async def rpc(self, ws, method, params):
        if method == "account/rateLimits/read":
            return {"rateLimitsByLimitId": {"codex": {}, "other": {"primary": {"usedPercent": 4}}}}
        return await super().rpc(ws, method, params)


async def continuation(host, actor):
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    base = f"targets/{target['targetId']}/threads/{SAVED}"

    def op(**fields):
        return dict(connectionEpoch=target["connectionEpoch"], operationId=str(uuid4()), **fields)

    check(success(await actor.post(base + "/resume", json=op()))["state"] == "confirmed", "error attach")
    for _ in range(2):
        view = success(await actor.get(base + "/control"))
        check(view["quotaRecovery"] == host.expected and view["thread"]["canSend"], "recovery hint")
    check(len(host.calls("account/rateLimits/read")) == 1, "hint cache")
    check(not host.calls("turn/start") and not host.calls("turn/steer"), "hint triggered a turn")
    before = len(host.calls("thread/turns/list"))
    for host.latest, host.status in (("replacement", "failed"), (TURN, "inProgress"), (TURN, "failed")):
        body = op(text="继续", expectedTurnId=None, inputVersion=view["inputVersion"])
        result = success(await actor.post(base + "/messages", json=body))
        if host.latest != TURN or host.status != "failed":
            check(result["state"] == "rejected" and not host.calls("turn/start"), "changed head accepted")
    check(
        result["state"] == "confirmed" and success(await actor.post(base + "/messages", json=body)) == result,
        "manual retry",
    )
    check(
        host.calls("thread/turns/list")[before:]
        == [dict(threadId=SAVED, limit=1, itemsView="notLoaded", sortDirection="desc")] * 3,
        "latest head lookup",
    )
    check(
        host.calls("turn/start")
        == [
            dict(
                threadId=SAVED,
                input=[dict(type="text", text="继续")],
                clientUserMessageId=body["operationId"],
            )
        ],
        "manual input",
    )
    check(
        len(host.calls("thread/resume")) == 1 and not host.calls("turn/steer"), "implicit restore or steering"
    )
    check(success(await actor.get(base + "/control"))["quotaRecovery"] is None, "obsolete quota hint")


def inert(view, pending):
    check(view["attachmentPending"] is pending, "attachment in flight")
    check(not view["serialMessages"] and view.get("inputVersion") is None, "unexpected input authority")
    check(not view["thread"]["attached"] and not view["thread"]["canSend"], "writable preview")
    check(view.get("quotaRecovery") is None, "unexpected quota hint")


async def control(host, actor):
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    base = f"targets/{target['targetId']}/threads/{SAVED}"
    epoch = target["connectionEpoch"]
    route = base + "/control"
    # A Python connection with no loaded threads can still have a stale
    # scan. A display hint alone must never grant write authority.
    index = success(await actor.get(f"targets/{target['targetId']}/active-threads"))
    saved = success(await actor.get(route))
    inert(saved, not index["loadedComplete"])
    check(saved["epoch"] == epoch and saved["thread"]["status"] == "notLoaded", "historical control")
    lookups = [p for p in host.calls("thread/list") if p.get("includedThreadIds") == [SAVED]]
    check(lookups and lookups[-1].get("useStateDbOnly") is True, "read-only membership check")
    check(not host.calls("thread/resume") and not host.calls("turn/start"), "history woke up")
    op = {"connectionEpoch": epoch, "operationId": str(uuid4())}
    pending = asyncio.create_task(actor.post(base + "/resume", json=op))
    try:
        ws, reply = await asyncio.wait_for(host.held.get(), 8)
        try:
            view = success(await asyncio.wait_for(actor.get(route), 4))
            check(not pending.done(), "resume already finished")
            inert(view, True)
        finally:
            await ws.send(reply)
    finally:
        response = await pending
    check(success(response)["state"] == "confirmed", "resume failed")
    ready = success(await actor.get(route))
    check(ready["thread"]["attached"] and ready["thread"]["canSend"], "not attached")
    check(not ready["attachmentPending"] and len(ready["inputVersion"]) == 64, "missing input snapshot")
    check(ready["serialMessages"] is True, "missing advertised followCurrent capability")
    check(not host.calls("account/rateLimits/read"), "unrequested quota lookup")
    await host.broadcast(
        {
            "method": "turn/started",
            "params": {"threadId": SAVED, "turn": {"id": "external", "status": "inProgress", "items": []}},
        }
    )
    async with asyncio.timeout(5):
        while True:
            changed = success(await actor.get(route))
            if changed["thread"]["status"] == "active":
                break
            await asyncio.sleep(0.05)
    check(changed["inputVersion"] != ready["inputVersion"], "stale input version")
    write = await actor.post(
        base + "/messages",
        json=op
        | {
            "operationId": str(uuid4()),
            "inputVersion": ready["inputVersion"],
            "text": "fixture",
            "expectedTurnId": None,
        },
    )
    check(success(write)["state"] == "rejected", "missing stale control receipt")
    check(len(host.calls("thread/resume")) == 1, "unexpected attachment")
    check(not host.calls("turn/start") and not host.calls("turn/steer"), "unexpected dispatch")


async def run(root, binary, dist, fixture):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with fixture(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, _):
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                if fixture is Pending:
                    await control(host, actor)
                elif fixture in (Ready, Unavailable):
                    await continuation(host, actor)
                else:
                    await quota(host, actor)
    print(
        "PASS",
        "Rust" if binary else "Python",
        fixture.__name__,
        "control and explicit continuation",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        for fixture in (Pending, Quota, Ready, Unavailable, Changed, Ordinary):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist, fixture))
    finish()
