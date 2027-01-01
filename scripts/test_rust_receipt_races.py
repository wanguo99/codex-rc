"""P0-06. Interleave human review, native resolution, signed pagination and a service restart."""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing
import json
from math import inf, nextafter
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_confirmation import Channel, ConfirmHost
from test_rust_delivery import reconnect
from test_rust_history import anchor, denied, history, seed, signer, view


class Host(ConfirmHost):
    gate = None

    async def handle(self, ws):
        # Withhold exactly one native identity reply. Continue servicing
        # other reads and notifications on this same SSH channel.
        class Wire:
            def __aiter__(self):
                return ws.__aiter__()

            async def send(wire, raw):
                if self.gate and wire is self.stream:
                    result = json.loads(raw).get("result")
                    if isinstance(result, dict) and "account" in result:
                        ready, held = self.gate
                        if ready():
                            self.gate = None
                            held.set_result(raw)
                            return
                await ws.send(raw)

        await super().handle(Wire())

    @asynccontextmanager
    async def pause_review(self, target, body, *, committed):
        # The fresh native lookup occurs both before the writer transaction
        # and before returning the record. Use durable state to select one.
        def ready():
            return (target.row(body)["reviewed_at"] is not None) == committed

        held = asyncio.get_running_loop().create_future()
        self.gate = ready, held
        task = asyncio.create_task(target.client.post(target.record(body) + "/review"))
        sent = False

        async def release():
            nonlocal sent
            if not sent and held.done() and not held.cancelled():
                sent = True
                await self.stream.send(held.result())

        try:
            await asyncio.wait_for(held, 3)
            check(not task.done(), "review request in flight")
            yield task, release
        finally:
            self.gate = None
            await release()
            await asyncio.gather(task, return_exceptions=True)


def evidence(target, body):
    row = target.row(body)
    audits = target.db.execute(
        """SELECT id,device_id,created_at FROM audit
         WHERE action='operation.review' AND operation_id=? ORDER BY id""",
        (body["operationId"],),
    )
    return row["reviewed_at"], [tuple(r) for r in audits]


async def unanswered(target, ident):
    url, body = await target.submit(ident)
    target.age(body, 61)
    await target.state(body, "unknown")
    return url, body


async def moves_across_page(target, peer, key):
    url, body = await unanswered(target, 51)
    # The last row on page one will leave the filtered result set while
    # its signed cursor is in use. Place two neighbours at precisely the
    # same timestamp and one at the next smaller representable time.
    stamp = 1712345678.1234567
    target.db.execute(
        "UPDATE central_operations SET updated_at=? WHERE operation_id=?", (stamp, body["operationId"])
    )
    source = target.row(body)

    def neighbour(delta):
        row = seed(target, source, "message", SAVED, "unknown", stamp)
        ident = str(UUID(int=UUID(body["operationId"]).int + delta))
        target.db.execute(
            "UPDATE central_operations SET operation_id=? WHERE operation_id=?", (ident, row["operationId"])
        )
        return dict(row, operationId=ident)

    above, below = neighbour(1), neighbour(-1)
    older = seed(target, source, "message", SAVED, "unknown", nextafter(stamp, -inf))
    signing = signer(target, source, key, state="unknown")
    first = await history(target, state="unknown", limit=2)
    token = signing.pack(anchor(view(source)))
    check(first == dict(items=[above, view(source)], nextCursor=token), "exact Python boundary")
    async with target.host.pause_review(target, body, committed=False) as (review, _):
        await target.host.resolved(51)
        await target.durable(body, "confirmed")
        check(not review.done(), "resolution preempts review")
    denied(review.result(), code="WRITE_REJECTED")
    check(evidence(target, body) == (None, []), "no uncommitted review")
    second = await history(target, peer, state="unknown", cursor=token, limit=1)
    check(second == dict(items=[below], nextCursor=signing.pack(anchor(below))), "same-time neighbour")
    last = await history(target, state="unknown", cursor=second["nextCursor"], limit=100)
    check(last == dict(items=[older], nextCursor=None), "adjacent timestamp")
    check((await history(target, state="unknown"))["items"] == [above, below, older], "filtered refresh")
    print("PASS confirmed before review, cursor survives disappearing anchor and adjacent times", flush=True)
    return (url, body), token


async def queued(target):
    url, body = await unanswered(target, 52)
    # Keep the real SQLite writer waiting through the native resolution.
    # A round trip on the same channel observes request removal before the
    # lock is released. Neither transaction can yet publish a result.
    async with target.host.pause_review(target, body, committed=False) as (review, release):
        with target.db:
            target.db.execute("BEGIN IMMEDIATE")
            async with asyncio.timeout(1.2):
                await release()
                check((await target.pending())["submitted"], "submitted pending request")
                await target.host.resolved(52)
                await target.cleared()
                check(
                    not review.done()
                    and evidence(target, body) == (None, [])
                    and target.row(body)["state"] == "unknown",
                    "both writes pending",
                )
    await target.durable(body, "confirmed")
    stamp, audits = evidence(target, body)
    result = success(review.result())
    check(
        result["reviewed"]
        and result["state"] in ("unknown", "confirmed")
        and stamp is not None
        and len(audits) == 1
        and audits[0][1] == target.client.headers["X-RC-Device"],
        "queued review committed once and positive evidence retained",
    )
    print("PASS resolution while the review is waiting for the writer", flush=True)
    return url, body


async def committed(target, peer):
    url, body = await unanswered(target, 53)
    endpoint = target.record(body) + "/review"
    async with target.host.pause_review(target, body, committed=True) as (review, _):
        proof = evidence(target, body)
        stamp, audits = proof
        check(
            stamp is not None and len(audits) == 1 and audits[0][1] == target.client.headers["X-RC-Device"],
            "first device audited before HTTP reply",
        )
        expected = view(target.row(body))
        check(expected["reviewed"] and expected["state"] == "unknown", "review alone leaves unknown")
        for _ in range(2):
            check(
                success(await peer.post(endpoint)) == expected and evidence(target, body) == proof,
                "stable duplicate",
            )
        await target.host.resolved(53)
        await target.durable(body, "confirmed")
        denied(await peer.post(endpoint), code="WRITE_REJECTED")
        check(not review.done(), "first response remains held")
    check(
        success(review.result()) == await target.state(body, "confirmed"), "readback sees native resolution"
    )
    check(evidence(target, body) == proof, "original audit and review timestamp preserved")
    print("PASS duplicate and late confirmation while initial HTTP review is pending", flush=True)
    return url, body


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)

    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with Host(root).listen() as host:
        with start() as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, password)
                link = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
                target = Channel(actor, host, db, link)
                await target.attach()
                async with login(url, cert.parent, password) as peer:
                    first, token = await moves_across_page(
                        target, peer, (path.parent / "session-key").read_bytes()
                    )
                    attempts = [first, await queued(target), await committed(target, peer)]
                    expected = [
                        (endpoint, body, await target.state(body, "confirmed"), evidence(target, body))
                        for endpoint, body in attempts
                    ]
        with start() as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            check(not initial, "existing isolated service")
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, password) as actor:
                target = Channel(actor, host, db, link)
                await reconnect(target, host.account)
                denied(
                    await actor.get(
                        target.base + "/operation-history", params={"state": "unknown", "cursor": token}
                    )
                )
                for endpoint, body, receipt, proof in expected:
                    check(await target.state(body, "confirmed") == receipt, "confirmed after restart")
                    check(
                        success(await actor.post(endpoint, json=body)) == receipt, "exact retry after restart"
                    )
                    check(evidence(target, body) == proof, "durable review")
                check([frame["id"] for frame in host.responses] == [51, 52, 53], "no replay")
                check(not host.calls("turn/start") and not host.calls("turn/steer"), "no native task")
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "restart receipts, audits and no replay", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
