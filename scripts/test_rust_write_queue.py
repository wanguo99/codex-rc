"""F23-024/026. Compare journal admission under a real SQLite lock on loopback fixtures."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from dataclasses import dataclass
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic
from uuid import UUID, uuid4

import httpx

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SAVED, login, success, workbench
from test_rust_accounts import USERS, rotate
from test_rust_control import ControlFixture


class Host(ControlFixture):
    """Synchronize the fresh identity reads immediately before journal admission."""

    gate = None

    async def rpc(self, ws, method, params):
        if method == "account/read" and self.gate is not None:
            arrived, release = self.gate
            self.gate = None
            arrived.set()
            await release.wait()
        return await super().rpc(ws, method, params)


@dataclass
class Attempt:
    host: Host
    actor: httpx.AsyncClient
    thread: str
    body: dict

    async def submit(self):
        return await self.actor.post(self.thread + "/resume", json=self.body)


async def heartbeat(ws, sequence):
    await ws.send(json.dumps({"type": "workbench.ping", "sequence": sequence}))
    async for raw in ws:
        event = json.loads(raw)
        if event["type"] == "workbench.pong":
            check(event["sequence"] == sequence and event["schemaVersion"] == 2, "workbench pong")
            return
    raise AssertionError("workbench disconnected")


def unavailable(response):
    check(response.status_code == 503, ("busy writer", response.status_code))
    data = response.json()
    request_id = data.pop("requestId")
    check(str(UUID(request_id)) == request_id, "request ID")
    check(
        data
        == {
            "detail": "Codex RC 数据服务暂不可用。",
            "code": "HTTP_503",
            "phase": "unverified",
            "nextAction": "reconcile",
        },
        "sanitized database error and reconciliation",
    )
    return request_id


def unpublished(db, attempts):
    check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "unexpected journal row")
    for attempt in attempts:
        check(not attempt.host.calls("thread/resume"), "unadmitted resume")
        check(not attempt.host.calls("turn/start") and not attempt.host.calls("turn/steer"), "message sent")


async def saturation(db, ws, attempts):
    # Distinct targets avoid per-connection serialization masking the global writer budget.
    waiting, extra = attempts[:-1], attempts[-1]
    release = asyncio.Event()
    gates = [asyncio.Event() for _ in waiting]
    for attempt, arrived in zip(waiting, gates, strict=True):
        attempt.host.gate = arrived, release
    db.execute("BEGIN IMMEDIATE")
    tasks = [asyncio.create_task(item.submit()) for item in waiting]
    try:
        async with asyncio.timeout(6):
            await asyncio.gather(*(event.wait() for event in gates))
        started = monotonic()
        release.set()
        await asyncio.sleep(0.15)
        check(not any(task.done() for task in tasks), "16 admitted requests")
        async with asyncio.timeout(1):
            overflow, summary, control, _ = await asyncio.gather(
                extra.submit(),
                extra.actor.get("targets"),
                extra.actor.get(extra.thread + "/control"),
                heartbeat(ws, 2),
            )
        quick = monotonic() - started
        check(
            not any(task.done() for task in tasks), "reader, heartbeat and overflow completed before expiry"
        )
        check(success(summary)["items"], "authorized read")
        check(not success(control)["thread"]["attached"], "history read remained passive")
        ids = {unavailable(overflow)}
        async with asyncio.timeout(3.5):
            # A waiter that gets the gate just before its own expiry can spend
            # a further 1.5 s obtaining the lock. Check the first deadline too.
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            first = monotonic() - started
            check(1.45 <= first < 2.4, "first lock or queue timeout")
            for response in await asyncio.gather(*tasks):
                ids.add(unavailable(response))
        elapsed = monotonic() - started
        check(len(ids) == 17, "distinct bounded refusals")
        unpublished(db, attempts)
    finally:
        release.set()
        db.rollback()
        await asyncio.gather(*tasks, return_exceptions=True)
    await asyncio.sleep(0.25)
    unpublished(db, attempts)
    print(
        f"PASS 16 waiting + 1 refused, reads and WSS by {quick:.3f}s, first timeout {first:.3f}s, drained {elapsed:.3f}s",
        flush=True,
    )


async def revoke_while_waiting(db, attempt):
    arrived, release = asyncio.Event(), asyncio.Event()
    attempt.host.gate = arrived, release
    db.execute("BEGIN IMMEDIATE")
    db.execute(
        "UPDATE devices SET revoked_at=unixepoch() WHERE id=?", (attempt.actor.headers["X-RC-Device"],)
    )
    task = asyncio.create_task(attempt.submit())
    try:
        await asyncio.wait_for(arrived.wait(), 4)
        release.set()
        await asyncio.sleep(0.15)
        check(not task.done(), "write did not wait for revocation")
        db.commit()
        response = await asyncio.wait_for(task, 3)
        check(response.status_code == 403, ("revoked writer", response.status_code))
    finally:
        release.set()
        db.rollback()
        await asyncio.gather(task, return_exceptions=True)
    unpublished(db, [attempt])


async def explicit_retry(db, attempt):
    receipt = success(await attempt.submit())
    check(receipt["state"] == "confirmed" and receipt["operationId"] == attempt.body["operationId"], "retry")
    check(success(await attempt.submit()) == receipt, "receipt readback")
    check(len(attempt.host.calls("thread/resume")) == 1, "duplicate dispatch")
    check(
        db.execute("SELECT operation_id,state FROM central_operations").fetchall()
        == [(attempt.body["operationId"], "confirmed")],
        "only the explicit retry was persisted",
    )
    body = dict(attempt.body, operationId=str(uuid4()), text="fixture", expectedTurnId="expired-turn")
    result = success(await attempt.actor.post(attempt.thread + "/messages", json=body))
    check(result["state"] == "rejected", "admitted stale turn")
    row = db.execute("SELECT state FROM central_operations WHERE operation_id=?", (body["operationId"],))
    check(row.fetchone() == ("rejected",), "durable pre-dispatch rejection")
    check(
        success(await attempt.actor.post(attempt.thread + "/messages", json=body)) == result,
        "rejected message retry readback",
    )
    check(not attempt.host.calls("turn/start") and not attempt.host.calls("turn/steer"), "stale turn sent")


async def exercise(root, binary, dist):
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(Host(root / f"fixture-{i}").listen()) for i in range(17)]
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, path = stack.enter_context(server)
        db = stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)))
        db.execute("PRAGMA foreign_keys=ON")
        admin = await stack.enter_async_context(login(url, cert.parent, initial))
        await rotate(admin, initial, secrets.token_urlsafe(24))
        attempts = []
        actor = admin
        for i, host in enumerate(hosts):
            # The reference enrollment budget permits four SSH registrations per identity.
            if i and i % 4 == 0:
                name, password = f"operator{i}", secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": name, "password": password}))
                actor = await stack.enter_async_context(login(url, cert.parent, password, name))
                await rotate(actor, password, secrets.token_urlsafe(24))
            target = success(await actor.post(ENROLL, json=host.enrollment(False)))
            thread = f"targets/{target['targetId']}/threads/{SAVED}"
            body = {"connectionEpoch": target["connectionEpoch"], "operationId": str(uuid4())}
            attempts.append(Attempt(host, actor, thread, body))
        async with workbench(admin, url, cert.parent, admin.headers["X-RC-Device"]) as ws:
            check(ws.subprotocol == "codex-rc-v2", "device-bound WSS")
            await asyncio.wait_for(heartbeat(ws, 1), 5)
            await saturation(db, ws, attempts)
            await asyncio.wait_for(heartbeat(ws, 3), 5)
        await revoke_while_waiting(db, attempts[-1])
        await explicit_retry(db, attempts[0])
        check(sum(len(host.calls("thread/resume")) for host in hosts) == 1, "late dispatch")
        check(db.execute("SELECT COUNT(*) FROM central_operations").fetchone() == (2,), "late journal write")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
        check(not any(host.unexpected for host in hosts), "unexpected native calls")
    print("PASS", "Rust" if binary else "Python", "F23-024/026", flush=True)


def run(binary, dist):
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(exercise(Path(tmp), binary, dist))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        run(binary, args.dist.resolve(strict=True))
    finish()
