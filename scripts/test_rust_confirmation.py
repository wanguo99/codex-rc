"""P0-05D/06. Match native interaction confirmations on private HTTPS and synthetic SSH only."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import time
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, approval, eventually, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_delivery import reconnect
from test_rust_history import denied, view
from test_rust_intent import IntentHost, hidden


def request(ident):
    frame = approval()
    frame["id"] = ident
    frame["params"]["itemId"] = f"synthetic-{ident}"
    return frame


class ConfirmHost(IntentHost):
    def __init__(self, root):
        super().__init__(root)
        self.loaded.clear()
        self.saved = {ACTIVE, SAVED}
        self.threads = [ACTIVE]
        self.pending = None
        self.stream = None

    async def rpc(self, ws, method, params):
        if method == "thread/resume":
            self.stream = ws
        return await super().rpc(ws, method, params)

    async def inject(self, frame):
        # Only the authenticated control connection receives requests.
        await self.stream.send(json.dumps(frame))

    async def resolved(self, ident, thread=ACTIVE):
        await self.inject(
            {"method": "serverRequest/resolved", "params": {"threadId": thread, "requestId": ident}}
        )

    async def resolve(self):
        # Called directly in the native receive loop for the fast case only.
        frame, self.pending = self.pending, None
        await self.resolved(frame["id"])


class Channel(Target):
    async def attach(self):
        check(success(await self.resume(0, self.body()))["state"] == "confirmed", "manual attachment")
        self.interactions = self.thread(0) + "/interactions"

    async def pending(self):
        items = success(await self.client.get(self.interactions))["pending"]
        check(len(items) <= 1, "single synthetic request")
        return items[0] if items else None

    async def cleared(self):
        async def absent():
            return not await self.pending()

        await eventually(absent, 3)

    async def offer(self, ident):
        await self.host.inject(request(ident))
        item = await eventually(self.pending)
        check(not item["submitted"], "not submitted by delivery alone")
        return item

    async def submit(self, ident, *, immediate=False):
        item = await self.offer(ident)
        url = self.interactions + "/" + item["key"] + "/responses"
        body = self.body(choice="decline", contextVersion=item["contextVersion"])
        before = len(self.host.responses)
        if immediate:
            self.host.pending = request(ident)
        response = success(await self.client.post(url, json=body))
        async with asyncio.timeout(3):
            while len(self.host.responses) == before:
                await asyncio.sleep(0.01)
        check(self.host.responses[before:] == [{"id": ident, "result": {"decision": "decline"}}], "one reply")
        row = self.row(body)
        check(
            row["action"] == "interaction" and row["origin_epoch"] == self.epoch and row["executor_id"],
            "binding",
        )
        if immediate:
            check(response["state"] in ("confirmed", "awaiting_confirmation"), "immediate receipt")
        else:
            check(
                response == view(row) and response["state"] == "awaiting_confirmation", "awaiting resolution"
            )
            card = await self.pending()
            check(card and card["submitted"] and card["key"] == item["key"], "submitted card remains visible")
        return url, body

    async def state(self, body, expected, *, offline=False):
        data = success(await self.client.get(self.record(body)))
        check(
            data == view(self.row(body), restricted=offline) and data["state"] == expected,
            ("interaction state", expected, data.get("state")),
        )
        return data

    async def durable(self, body, expected):
        # Poll only SQLite. A public receipt read could itself cause repair.
        async with asyncio.timeout(3):
            while self.row(body)["state"] != expected:
                await asyncio.sleep(0.01)

    def age(self, body, seconds):
        self.db.execute(
            "UPDATE central_operations SET updated_at=? WHERE operation_id=?",
            (time() - seconds, body["operationId"]),
        )

    async def review(self, body):
        result = success(await self.client.post(self.record(body) + "/review"))
        check(result["state"] == "unknown" and result["reviewed"], "reviewed but unresolved")
        return self.row(body)["reviewed_at"]


async def matching(target, other):
    host = target.host
    path, body = await target.submit(41)
    await other.offer(41)
    await other.host.resolved(41)
    await other.cleared()
    check(not other.host.responses, "other target resolved independently")
    await host.resolved(41, SAVED)
    await host.resolved("41")
    await host.resolved(410)
    await host.inject(
        {"method": "serverRequest/resolved", "params": {"thread": {"id": ACTIVE}, "requestId": 41}}
    )
    # An identical native repeat keeps the actual association.
    await host.inject(request(41))
    pending = await target.pending()
    check(pending and pending["submitted"] and pending["key"] in path, "unrelated events ignored")
    await target.state(body, "awaiting_confirmation")
    await host.resolved(41)
    await target.cleared()
    await target.durable(body, "confirmed")
    result = await target.state(body, "confirmed")
    await host.resolved(41)
    check(success(await target.client.post(path, json=body)) == result, "confirmed retry")
    check(len(host.responses) == 1, "no duplicate reply")
    _, fast = await target.submit(42, immediate=True)
    await target.cleared()
    await target.durable(fast, "confirmed")
    await target.state(fast, "confirmed")
    print("PASS exact native matching, repeated and immediate confirmations", flush=True)


async def removed(target):
    host = target.host
    url, body = await target.submit(48)
    # Retirement discards the native request object. An event for that
    # vanished request must not upgrade the receipt, even on this epoch.
    host.loaded.discard(ACTIVE)
    await host.inject({"method": "thread/closed", "params": {"threadId": ACTIVE}})
    await host.resolved(48)
    await target.state(body, "awaiting_confirmation")
    target.age(body, 61)
    await target.state(body, "unknown")
    await host.resolved(48)
    check(success(await target.client.post(url, json=body))["state"] == "unknown", "missing request evidence")
    check(len(host.responses) == 1 and not host.calls("turn/start"), "no retry on closed thread")
    print("PASS removed request does not prove confirmation", flush=True)


async def stale(target):
    for ident, field in ((43, "request"), (44, "executor_id"), (45, "origin_epoch")):
        path, body = await target.submit(ident)
        if field == "request":
            # Same public key, different native object. Its resolution cannot
            # establish the outcome of the previously submitted interaction.
            replacement = request(ident)
            replacement["params"]["reason"] = "new synthetic request"
            await target.host.inject(replacement)

            async def changed():
                current = await target.pending()
                return (
                    current if current and current.get("reason") == replacement["params"]["reason"] else None
                )

            current = await eventually(changed, 3)
            check(current["key"] in path and current["submitted"], "changed request keeps key and status")
        else:
            target.db.execute(
                f"UPDATE central_operations SET {field}=? WHERE operation_id=?",
                (str(uuid4()), body["operationId"]),
            )
        await target.host.resolved(ident)
        await target.cleared()
        await target.state(body, "awaiting_confirmation")
        target.age(body, 61)
        await target.state(body, "unknown")
        await target.review(body)
        check(
            success(await target.client.post(path, json=body))["state"] == "unknown", "no stale confirmation"
        )
    print("PASS replaced request, executor or epoch never supplies positive evidence", flush=True)


async def late(target):
    url, body = await target.submit(46)
    record = target.record(body)
    denied(await target.client.post(record + "/review"), code="WRITE_REJECTED")
    target.age(body, 59)
    await target.state(body, "awaiting_confirmation")
    target.age(body, 60)
    await target.state(body, "unknown")
    stamp = await target.review(body)
    check(stamp is not None, "review timestamp")
    await target.host.resolved(46)
    await target.cleared()
    await target.durable(body, "confirmed")
    receipt = await target.state(body, "confirmed")
    check(receipt["reviewed"] and target.row(body)["reviewed_at"] == stamp, "review timestamp retained")
    denied(await target.client.post(record + "/review"), code="WRITE_REJECTED")
    check(success(await target.client.post(url, json=body)) == receipt, "late confirmed retry")
    events = target.db.execute(
        "SELECT COUNT(*) FROM audit WHERE operation_id=? AND action='operation.review'",
        (body["operationId"],),
    ).fetchone()
    check(events[0] == 1, "no second review")
    print("PASS 59/60 second boundary, late native confirmation preserves first review", flush=True)


async def loss(target):
    host = target.host
    url, body = await target.submit(47)
    async with asyncio.timeout(3):
        await host.stream.close(code=1011)
        await target.durable(body, "unknown")
    await target.state(body, "unknown", offline=True)
    hidden(await target.client.post(target.record(body) + "/review"))
    success(await target.client.post(target.base + "/disconnect", json={}))
    host.loaded.clear()
    await reconnect(target, host.account)
    await target.state(body, "unknown")
    stamp = await target.review(body)
    await target.attach()
    await target.offer(47)
    await host.resolved(47)
    await target.cleared()
    latest = await target.state(body, "unknown")
    check(
        target.row(body)["reviewed_at"] == stamp
        and success(await target.client.post(url, json=body)) == latest,
        "same raw id after reconnect never confirms prior operation",
    )
    check(
        [frame["id"] for frame in host.responses] == list(range(41, 48)), "exactly one answer per submission"
    )
    check(not host.calls("turn/start") and not host.calls("turn/steer"), "no native task")
    print("PASS transport loss and request ID reuse after reconnect", flush=True)


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with ConfirmHost(root / "one").listen() as first, ConfirmHost(root / "two").listen() as second:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (first, second)))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                a, b = [
                    Channel(
                        actor, h, db, success(await actor.post(ENROLL, json=h.enrollment(remember=False)))
                    )
                    for h in (first, second)
                ]
                await a.attach()
                await b.attach()
                await matching(a, b)
                await removed(b)
                await stale(a)
                await late(a)
                await loss(a)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "native interaction evidence", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
