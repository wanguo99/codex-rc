"""P0-04C. Operation admission over HTTPS against isolated SSH and synthetic native targets."""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID, uuid4

from websockets.exceptions import ConnectionClosed

from codex_rc.server.operation_capacity import CAPACITY, operation_usage
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost, conflict, hidden
from test_rust_roles import online


class Host(IntentHost):
    def __init__(self, root):
        super().__init__(root)
        self.loaded.clear()
        self.threads = [str(uuid4()) for _ in range(10)]
        self.saved = set(self.threads)
        self.pending = self.pause = None
        self.running = False
        self.held = []

    async def handle(self, ws):
        # Delay only selected replies. A blocked read loop would accidentally
        # serialize every account/read and every write on the same transport.
        self.clients.add(ws)
        try:
            async for raw in ws:
                frame = json.loads(raw)
                self.frames.append(frame)
                method = frame.get("method")
                if not method or "id" not in frame:
                    continue
                result = await self.rpc(ws, method, frame.get("params", {}))
                response = json.dumps({"id": frame["id"], "result": result})
                if method == self.pause:
                    self.held.append((ws, response))
                else:
                    await ws.send(response)
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    @asynccontextmanager
    async def hold(self, method, requests):
        self.pause = method
        tasks = [asyncio.create_task(request) for request in requests]
        try:
            async with asyncio.timeout(8):
                while len(self.held) < len(tasks):
                    for task in tasks:
                        if task.done():
                            result = task.result()
                            raise AssertionError(
                                (method, result.status_code, result.json().get("code"), "early completion")
                            )
                    await asyncio.sleep(0.01)
            yield tasks
        finally:
            self.pause = None
            for ws, response in self.held:
                await ws.send(response)
            self.held.clear()
            await asyncio.gather(*tasks, return_exceptions=True)


def refused(response, code, status=409):
    data = response.json()
    check(
        response.status_code == status and data.get("code") == code,
        (code, response.status_code, data.get("code")),
    )
    check((data.get("phase"), data.get("nextAction")) == ("before_dispatch", "correct"), (code, "phase"))
    check(UUID(data["requestId"]).version == 4 and "x-rc-stub" not in response.headers, "refusal envelope")


class Target:
    def __init__(self, client, host, db, link):
        self.client = client
        self.host = host
        self.db = db
        self.id = link["targetId"]
        self.base = f"targets/{self.id}"
        self.epoch = link["connectionEpoch"]

    def body(self, **fields):
        return dict(operationId=str(uuid4()), connectionEpoch=self.epoch, **fields)

    def thread(self, index):
        return self.base + "/threads/" + self.host.threads[index]

    def record(self, body):
        return self.base + "/operations/" + body["operationId"]

    def row(self, body):
        return self.db.execute(
            "SELECT * FROM central_operations WHERE target_id=? AND operation_id=?",
            (self.id, body["operationId"]),
        ).fetchone()

    def resume(self, index, body):
        return self.client.post(self.thread(index) + "/resume", json=body)

    def message(self, index, body):
        return self.client.post(self.thread(index) + "/messages", json=body)

    def create(self, body):
        return self.client.post(self.base + "/threads", json=body)

    async def switch(self, account):
        old = self.epoch
        success(await self.client.post(self.base + "/disconnect", json={"connectionEpoch": old}))
        self.host.account = account
        self.epoch = (await online(self.client, self.host, self.id))["connectionEpoch"]
        check(self.epoch != old, "new epoch")


async def parallel(target, other):
    messages = []
    for i in range(5):
        check(success(await target.resume(i, target.body()))["state"] == "confirmed", "resume")
        messages.append(target.body(text="synthetic", expectedTurnId=None))
    first = [target.message(i, messages[i]) for i in range(4)]
    async with target.host.hold("turn/start", first) as tasks:
        records = [target.row(message) for message in messages[:4]]
        check(
            all(r["state"] == "submitting" and r["origin_epoch"] == target.epoch for r in records),
            "four live submissions",
        )
        check(len({UUID(r["executor_id"]) for r in records}) == 4, "distinct executors")
        # An active operation cannot expire solely because its timestamp is old.
        target.db.execute(
            "UPDATE central_operations SET updated_at=1 WHERE operation_id=?", (messages[0]["operationId"],)
        )
        async with asyncio.timeout(5):
            duplicate = success(await target.message(0, messages[0]))
            check(duplicate["state"] == "submitting", "existing ID precedes busy check")
            refused(await target.message(0, dict(messages[0], operationId=str(uuid4()))), "WRITE_REJECTED")
            refused(await target.message(4, messages[4]), "WRITE_BUSY", 429)
            check(
                target.row(messages[4]) is None and len(target.host.held) == 4, "fifth operation not queued"
            )
            check(success(await other.resume(0, other.body()))["state"] == "confirmed", "independent target")
    check(all(success(task.result())["state"] == "confirmed" for task in tasks), "four confirmations")
    calls = target.host.calls("turn/start")
    check(len(calls) == 4 and {c["threadId"] for c in calls} == set(target.host.threads[:4]), "no replay")
    print("PASS four concurrent native requests, fifth refusal and target independence", flush=True)


async def leases(target):
    db = target.db
    body = target.body()
    replacement = str(uuid4())
    db.execute(f"""CREATE TRIGGER swap_executor AFTER INSERT ON central_operations
        WHEN NEW.state='submitting' BEGIN
        UPDATE central_operations SET executor_id='{replacement}' WHERE target_id=NEW.target_id
        AND operation_id=NEW.operation_id; END""")
    before = len(target.host.calls("thread/resume"))
    try:
        reply = await target.resume(6, body)
    finally:
        db.execute("DROP TRIGGER swap_executor")
    check(len(target.host.calls("thread/resume")) == before, "stale executor dispatched")
    check(target.row(body)["executor_id"] == replacement, "executor retained")
    initial = success(reply)["state"]
    check(
        initial == target.row(body)["state"] == "unknown",
        "old executor cannot reject",
    )
    create = target.body(cwd=target.host.cwd)
    async with target.host.hold("thread/start", [target.create(create)]) as tasks:
        current = target.row(create)
        check(current["state"] == "submitting" and current["thread_id"] == "", "pending create")
        replacement = str(uuid4())
        db.execute(
            "UPDATE central_operations SET executor_id=? WHERE operation_id=?",
            (replacement, create["operationId"]),
        )
    final = success(tasks[0].result())["state"]
    record = target.row(create)
    check(
        record["executor_id"] == replacement
        and record["state"] == final == "unknown"
        and record["thread_id"] == "",
        "old create cannot publish returned thread",
    )
    message = target.body(text="synthetic", expectedTurnId=None)
    async with target.host.hold("turn/start", [target.message(4, message)]) as tasks:
        db.execute(
            "UPDATE central_operations SET state='rejected' WHERE operation_id=?", (message["operationId"],)
        )
    check(
        success(tasks[0].result())["state"] == "rejected" and target.row(message)["state"] == "rejected",
        "late result cannot downgrade terminal record",
    )
    print("PASS stale executor before and after dispatch", initial, final, flush=True)


def reserve(target, source):
    db = target.db
    batch = str(uuid4())
    db.execute(
        """INSERT INTO central_batches
               (target_id,batch_id,workspace_id,user_id,actor_device,account_scope,origin_epoch,executor_id,
                action,fingerprint,item_count,created_at)
               SELECT target_id,?,workspace_id,user_id,actor_device,account_scope,origin_epoch,?,
               'archive',fingerprint,4,created_at FROM central_operations WHERE operation_id=?""",
        (batch, str(uuid4()), source["operationId"]),
    )
    ids = [batch]
    for pos, decision in enumerate(("pending", "skipped", "rejected", "admitted")):
        op = str(uuid4())
        thread = f"fixture-{pos}"
        ids.append(op)
        db.execute(
            """INSERT INTO central_batch_members
                   (target_id,batch_id,position,thread_id,operation_id,fingerprint,decision,updated_at)
                   VALUES(?,?,?,?,?,'fixture',?,unixepoch())""",
            (target.id, batch, pos, thread, op, decision),
        )
        if decision == "admitted":
            db.execute(
                """INSERT INTO central_operations
                       (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                        created_at,updated_at,account_scope,origin_epoch,executor_id)
                       SELECT target_id,workspace_id,user_id,?,?,'archive','fixture','confirmed',
                       created_at,created_at,account_scope,origin_epoch,executor_id FROM central_batches
                       WHERE batch_id=?""",
                (op, thread, batch),
            )
    return ids


async def scopes(target):
    original = target.host.account
    create = target.body(cwd=target.host.cwd)
    first = success(await target.create(create))
    check(first["state"] == "confirmed" and first["threadId"], "created thread")
    reserved = reserve(target, create)
    await target.switch(original)
    stale = dict(create, operationId=str(uuid4()))
    refused(await target.create(stale), "STALE_SCOPE")
    check(target.row(stale) is None, "unregistered stale ID")
    check(success(await target.create(create)) == first, "old epoch receipt")
    conflict(await target.create(dict(create, connectionEpoch=target.epoch)))
    for ident in reserved:
        conflict(await target.create(dict(create, operationId=ident)))
        conflict(await target.create(dict(create, operationId=ident, connectionEpoch=target.epoch)))
    check(len(target.host.calls("thread/start")) == 1, "no reserved write")

    # A real native-account change must hide old receipts but cannot free a
    # thread that already has an unresolved non-configuration operation.
    blocked = target.body()
    db = target.db
    for op, index, action, state in (
        (blocked["operationId"], 1, "message", "unknown"),
        (str(uuid4()), 5, "interaction", "awaiting_confirmation"),
    ):
        db.execute(
            """INSERT INTO central_operations
                (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                 created_at,updated_at,account_scope,origin_epoch,executor_id)
                SELECT target_id,workspace_id,user_id,?,?,?,'fixture',?,
                unixepoch(),unixepoch(),account_scope,origin_epoch,? FROM central_operations WHERE operation_id=?""",
            (op, target.host.threads[index], action, state, str(uuid4()), create["operationId"]),
        )
    record = target.record(blocked)
    await target.switch("alternate-fixture")
    hidden(await target.client.get(record))
    hidden(await target.client.post(record + "/review"))
    for ident in reserved[:2]:
        hidden(await target.create(dict(create, operationId=ident)))
    for index in (1, 5):
        refused(await target.resume(index, target.body()), "WRITE_REJECTED")
    check(success(await target.resume(2, target.body()))["state"] == "confirmed", "other thread")
    await target.switch(original)
    fresh = target.body()
    refused(await target.resume(1, fresh), "WRITE_REJECTED")
    check(target.row(fresh) is None, "no conflicting submission")
    reviewed = success(await target.client.post(record + "/review"))
    check(reviewed["state"] == "unknown" and reviewed["reviewed"], "explicit review")
    check(success(await target.resume(1, fresh))["state"] == "confirmed", "unblocked after review")
    current = target.body(cwd=target.host.cwd)
    check(success(await target.create(current))["state"] == "confirmed", "current epoch create")
    print("PASS epochs, reservations, account isolation and review", flush=True)
    return current


async def capacity(target, other, create):
    db = target.db
    admitted = db.execute(
        "SELECT count(*) FROM central_operations WHERE target_id=?", (target.id,)
    ).fetchone()[0]
    check(operation_usage(db, target.id) == admitted + 3, "unadmitted members counted once")
    fill = CAPACITY - 1 - operation_usage(db, target.id)
    source = target.row(create)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.executemany(
            """INSERT INTO central_operations
                       (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at)
                       VALUES(?,?,?,?,'historical','resume','fixture','confirmed',1,1)""",
            ((target.id, source["workspace_id"], source["user_id"], str(uuid4())) for _ in range(fill)),
        )
    check(operation_usage(db, target.id) == 9999, "last durable slot")
    check(success(await target.resume(3, target.body()))["state"] == "confirmed", "admitted once")
    full = target.body()
    refused(await target.resume(4, full), "WRITE_CAPACITY", 503)
    check(target.row(full) is None and operation_usage(db, target.id) == 10000, "target capacity")
    before = len(target.host.calls("thread/start"))
    unknown = db.execute(
        "SELECT operation_id FROM central_operations WHERE target_id=? AND state='unknown'", (target.id,)
    ).fetchall()
    check(unknown, "retained reviewed record")
    for offset in (-35, 35):
        db.execute(
            """UPDATE central_operations SET updated_at=unixepoch()+?*86400, created_at=unixepoch()+?*86400
                  WHERE operation_id=?""",
            (offset, offset, create["operationId"]),
        )
        current = success(await target.client.get(target.record(create)))
        check(
            current["threadId"] == source["thread_id"] and success(await target.create(create)) == current,
            "old receipt",
        )
        refused(await target.resume(4, full), "WRITE_CAPACITY", 503)
    check(
        len(target.host.calls("thread/start")) == before and operation_usage(db, target.id) == 10000,
        "permanent reservation",
    )
    check(
        all(target.row({"operationId": row[0]})["state"] == "unknown" for row in unknown),
        "no unknown evicted",
    )
    check(success(await other.resume(7, other.body()))["state"] == "confirmed", "separate capacity")
    print("PASS durable capacity including unadmitted members, old and future timestamps", flush=True)


async def run(root, binary, dist):
    port = free_port()
    async with Host(root / "first").listen() as first, Host(root / "second").listen() as second:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (first, second)))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as client:
                await rotate(client, initial, secrets.token_urlsafe(24))
                a, b = [
                    Target(client, host, db, success(await client.post(ENROLL, json=host.enrollment())))
                    for host in (first, second)
                ]
                await parallel(a, b)
                await leases(a)
                create = await scopes(b)
                await capacity(b, a, create)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "operation admission", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
