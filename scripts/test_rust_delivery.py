"""P0-04D. Write delivery and exact receipt visibility on isolated HTTPS and synthetic SSH targets."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_admission import Host, Target, refused
from test_rust_intent import hidden
from test_rust_roles import online


class Delivery(Host):
    fault = None

    async def rpc(self, ws, method, params):
        if method == "account/read" and self.account in (None, "apiKey"):
            return {
                "account": None if self.account is None else {"type": "apiKey"},
                "requiresOpenaiAuth": False,
            }
        result = await super().rpc(ws, method, params)
        if method == "fs/getMetadata" and self.fault:
            fault, self.fault = self.fault, None
            if fault == "directory":
                return {"isDirectory": False, "isFile": True, "isSymlink": False}
            if fault == "account":
                self.account = "changed-fixture"
            if fault == "before-close":
                await ws.close(code=1011)
        if method == "turn/start" and self.fault:
            fault, self.fault = self.fault, None
            if fault == "malformed":
                return {}
            if fault == "after-close":
                # The synthetic native handler already produced a real turn.
                # Close the stream before the result reaches the RC service.
                check(result["turn"]["status"] == "inProgress", "native result")
                await ws.close(code=1011)
        return result


async def disconnect(target):
    success(await target.client.post(target.base + "/disconnect", json={"connectionEpoch": target.epoch}))


async def reconnect(target, account):
    target.host.account = account
    old = target.epoch
    target.epoch = (await online(target.client, target.host, target.id))["connectionEpoch"]
    check(target.epoch != old, "replacement connection")


def delivery(target, body, state):
    record = target.row(body)
    check(
        record and record["state"] == state and record["origin_epoch"] == body["connectionEpoch"],
        ("durable", state),
    )
    events = target.db.execute(
        "SELECT outcome FROM audit WHERE operation_id=? ORDER BY id", (body["operationId"],)
    )
    check([r[0] for r in events] == ["submitting", state], ("transitions", state))


def masked(response, body, reviewed=False):
    data = success(response)
    check(
        data["operationId"] == body["operationId"]
        and data["state"] == "unknown"
        and data["threadId"] is None
        and data["reviewed"] is reviewed,
        "restricted receipt",
    )
    return data


def hidden_write(response):
    hidden(response)
    data = response.json()
    check(
        data.get("code") == "HTTP_404"
        and data.get("phase") == "unverified"
        and data.get("nextAction") == "reconcile",
        "hidden write is not proof of non-delivery",
    )


async def preflight(target, peer):
    host = target.host
    account = host.account
    body = target.body(cwd=host.cwd)
    host.fault = "directory"
    rejected = success(await target.create(body))
    check(rejected["state"] == "rejected", "directory rejection")
    check(success(await peer.get(target.record(body))) == rejected, "peer rejected receipt")
    check(success(await target.create(body)) == rejected, "duplicate rejected")
    delivery(target, body, "rejected")

    body = target.body(cwd=host.cwd)
    async with host.hold("fs/getMetadata", [target.create(body)]) as tasks:
        check(target.row(body)["state"] == "submitting", "registered before directory response")
        host.held.clear()
        await disconnect(target)
    hidden_write(tasks[0].result())
    delivery(target, body, "rejected")
    hidden(await peer.get(target.record(body)))
    await reconnect(target, account)
    check(success(await target.create(body))["state"] == "rejected", "old generation result")

    for fault in ("account", "before-close"):
        body = target.body(cwd=host.cwd)
        host.fault = fault
        reply = await target.create(body)
        hidden_write(reply)
        delivery(target, body, "rejected")
        hidden(await peer.get(target.record(body)))
        if fault == "account":
            success(await target.client.post(target.base + "/disconnect", json={}))
            await reconnect(target, account)
            check(success(await peer.get(target.record(body)))["state"] == "rejected", "original account")
    check(not host.calls("thread/start"), "pre-dispatch write")
    print("PASS pre-dispatch refusals and changed scope", flush=True)


async def message(target, index, fault):
    resume = target.body()
    check(success(await target.resume(index, resume))["state"] == "confirmed", "attached")
    body = target.body(text="synthetic input", expectedTurnId=None)
    target.host.fault = fault
    response = await target.message(index, body)
    check(success(response)["state"] == "unknown", "unconfirmed native result")
    delivery(target, body, "unknown")
    return resume, body, response


async def abandoned(target, peer):
    success(await target.resume(0, target.body()))
    body = target.body(text="synthetic input", expectedTurnId=None)
    async with target.host.hold("turn/start", [target.message(0, body)]) as tasks:
        check(target.row(body)["state"] == "submitting", "awaiting real reply")
        tasks[0].cancel()
        await asyncio.gather(tasks[0], return_exceptions=True)

    async def complete():
        return target.row(body)["state"] != "submitting"

    await eventually(complete)
    delivery(target, body, "confirmed")
    receipt = success(await peer.get(target.record(body)))
    duplicate = success(await peer.post(target.thread(0) + "/messages", json=body))
    check(receipt == duplicate and receipt["state"] == "confirmed", "lost HTTP result")
    check(len(target.host.calls("turn/start")) == 1, "abandoned request replay")


async def known(target, peer, other):
    await abandoned(target, peer)
    account = target.host.account
    confirmed, body, response = await message(target, 1, "malformed")
    path = target.record(body)
    unknown = success(response)
    check(
        unknown["threadId"] == target.host.threads[1] and success(await peer.get(path)) == unknown,
        "peer visibility",
    )
    hidden(await other.get(path))
    hidden(await other.post(path + "/review"))
    hidden_write(await other.post(target.thread(1) + "/messages", json=body))
    check(
        success(await peer.post(target.thread(1) + "/messages", json=body)) == unknown,
        "malformed result replay",
    )
    _, lost, reply = await message(target, 2, "after-close")
    masked(reply, lost)
    masked(await peer.get(target.record(lost)), lost)
    masked(await peer.get(path), body)
    hidden(await other.get(path))
    hidden(await peer.get(target.record(confirmed)))
    hidden(await peer.post(path + "/review"))
    masked(await target.message(1, body), body)
    fresh = target.body(text="fresh synthetic input", expectedTurnId=None)
    refused(await target.message(1, fresh), "NATIVE_IDENTITY_UNAVAILABLE")
    check(target.row(fresh) is None, "offline admission")

    success(await target.client.post(target.base + "/disconnect", json={}))
    await reconnect(target, "alternate-fixture")
    hidden(await peer.get(path))
    hidden(await peer.post(path + "/review"))
    hidden_write(await peer.post(target.thread(1) + "/messages", json=body))
    await target.switch(account)
    check(success(await peer.get(path)) == unknown, "known account returns")
    check(success(await target.message(1, body)) == unknown, "receipt after generation change")
    checked = success(await peer.post(path + "/review"))
    check(
        checked["reviewed"]
        and checked["state"] == "unknown"
        and checked["threadId"] == target.host.threads[1],
        "known review",
    )
    check(success(await peer.post(path + "/review")) == checked, "stable review")
    check(len(target.host.calls("turn/start")) == 3, "post-dispatch replay")
    print("PASS malformed, disconnected and abandoned results", flush=True)


def fixture(target, source, action, legacy=False):
    body = target.body()
    existing = target.row(source)
    target.db.execute(
        """INSERT INTO central_operations
        (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at,
         account_scope,origin_epoch)
         VALUES(?,?,?,?,?,?,'fixture','unknown',1,1,?,?)""",
        (
            target.id,
            existing["workspace_id"],
            existing["user_id"],
            body["operationId"],
            "" if action == "plan_tool" else target.host.threads[8],
            action,
            None if legacy else existing["account_scope"],
            None if legacy else existing["origin_epoch"],
        ),
    )
    return body


async def accountless(target, peer, other):
    confirmed, body, response = await message(target, 0, "malformed")
    path = target.record(body)
    check(target.row(body)["account_scope"].startswith("connection:"), "connection-scoped principal")
    check(success(response)["threadId"] == target.host.threads[0], "same connection")
    plans = [target.record(fixture(target, body, kind)) for kind in ("plan_tool", "plan_release")]
    for plan in plans:
        check(success(await peer.get(plan))["state"] == "unknown", "matching plan scope")
    legacy = fixture(target, body, "resume", legacy=True)
    hidden(await peer.get(target.record(legacy)))
    await disconnect(target)
    hidden(await peer.get(target.record(confirmed)))
    hidden(await other.get(path))
    hidden(await other.post(path + "/review"))
    masked(await peer.get(path), body)
    masked(await peer.post(path + "/review"), body, True)
    masked(await peer.get(target.record(legacy)), legacy)
    masked(await peer.post(target.record(legacy) + "/review"), legacy, True)
    for plan in plans:
        hidden(await peer.get(plan))
        hidden(await peer.post(plan + "/review"))
    await reconnect(target, "apiKey")
    api_resume, api, reply = await message(target, 1, "malformed")
    check(success(reply)["threadId"] == target.host.threads[1], "API key connection")
    masked(await peer.get(path), body, True)
    await target.switch("signed-in-fixture")
    hidden(await peer.get(target.record(api_resume)))
    masked(await peer.get(target.record(api)), api)
    masked(await peer.post(target.record(api) + "/review"), api, True)
    masked(await peer.post(target.thread(1) + "/messages", json=api), api, True)
    hidden(await peer.get(target.record(legacy)))
    for plan in plans:
        hidden(await peer.get(plan))
        hidden(await peer.post(plan + "/review"))
    check(len(target.host.calls("turn/start")) == 2, "connection scope replay")
    print("PASS accountless, API key and plan restrictions", flush=True)


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with (
        Delivery(root / "pre").listen() as first,
        Delivery(root / "known").listen() as second,
        Delivery(root / "anonymous").listen() as third,
    ):
        third.account = None
        hosts = (first, second, third)
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                temporary = secrets.token_urlsafe(24)
                success(await actor.post(USERS, json={"username": "other", "password": temporary}))
                async with (
                    login(url, cert.parent, password) as peer,
                    login(url, cert.parent, temporary, "other") as other,
                ):
                    await rotate(other, temporary, secrets.token_urlsafe(24))
                    a, b, c = [
                        Target(
                            actor,
                            host,
                            db,
                            success(await actor.post(ENROLL, json=host.enrollment(remember=False))),
                        )
                        for host in hosts
                    ]
                    await preflight(a, peer)
                    await known(b, peer, other)
                    await accountless(c, peer, other)
                    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "delivery and exact receipts", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
