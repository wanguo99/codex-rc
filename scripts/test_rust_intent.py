"""P0-03C. Compare synthetic operation intents with the Python journal over HTTPS."""

import argparse
import asyncio
from contextlib import closing
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from types import SimpleNamespace
from uuid import uuid4

from codex_rc.server.controls import CreateBody, InteractionBody, MessageBody, OperationBody
from codex_rc.server.operation_journal import OperationJournal
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, TURN, Fixture, eventually, login, success
from test_rust_accounts import USERS, rotate


class IntentHost(Fixture):
    async def rpc(self, ws, method, params):
        # Python also initializes a history-only client without approval rights.
        if method == "initialize" and params["capabilities"] == {"experimentalApi": True}:
            return {"userAgent": "synthetic/1"}
        return await super().rpc(ws, method, params)


def conflict(response):
    check(response.status_code == 409, ("operation conflict", response.status_code))
    data = response.json()
    check(data.get("code") == "OPERATION_ID_CONFLICT", "conflict code")
    check(data.get("phase") == "unverified" and data.get("nextAction") == "reconcile", "reconcile")


def hidden(response):
    check(response.status_code == 404, ("hidden receipt", response.status_code))
    check("operationId" not in response.json() and "threadId" not in response.json(), "private result")


def row(db, body):
    return db.execute(
        "SELECT * FROM central_operations WHERE operation_id=?", (body["operationId"],)
    ).fetchone()


def verify(db, key, action, thread, payload, request=None):
    record = row(db, payload)
    model = {
        "message": MessageBody,
        "create": CreateBody,
        "resume": OperationBody,
        "interaction": InteractionBody,
    }[action]
    owner = SimpleNamespace(workspace_id=record["workspace_id"], user_id=record["user_id"])
    expected = OperationJournal.fingerprint(
        SimpleNamespace(key=key),
        owner,
        record["target_id"],
        thread,
        action,
        model.model_validate(payload),
        request,
    )
    check(hmac.compare_digest(record["fingerprint"], expected), ("Python fingerprint", action))


async def interactions(host, db, key, actor, peer, base, operation):
    success(await actor.post(f"{base}/threads/{ACTIVE}/resume", json=operation()))
    path = f"{base}/threads/{ACTIVE}/interactions"

    async def pending():
        return success(await actor.get(path))["pending"]

    request = (await eventually(pending))[0]
    reply = f"{path}/{request['key']}/responses"
    before = db.execute("SELECT count(*) FROM central_operations").fetchone()[0]
    for fields, code in [
        ({}, "WRITE_REJECTED"),
        ({"choice": "decline", "dismiss": True}, "WRITE_REJECTED"),
        ({"choice": "cancel", "answers": {}}, "WRITE_REJECTED"),
        ({"choice": "invalid"}, "INVALID_REQUEST"),
        ({"answers": {"part": ["x", "y"]}}, "INVALID_REQUEST"),
        ({"answers": {"": ["x"]}}, "INVALID_REQUEST"),
        ({"answers": {"part": ["x" * 8001]}}, "INVALID_REQUEST"),
    ]:
        invalid = operation(contextVersion=request["contextVersion"], **fields)
        response = await actor.post(reply, json=invalid)
        data = response.json()
        check(response.status_code == 422 and data.get("code") == code, "malformed interaction")
        check((data.get("phase"), data.get("nextAction")) == ("before_dispatch", "correct"), "phase")
    check(db.execute("SELECT count(*) FROM central_operations").fetchone()[0] == before, "no receipt")
    check(not host.responses, "invalid interaction not delivered")
    body = operation(contextVersion=request["contextVersion"], choice="decline")
    success(await actor.post(reply, json=body))

    async def confirmed():
        result = success(await peer.get(base + "/operations/" + body["operationId"]))
        return result if result["state"] == "confirmed" else None

    receipt = await eventually(confirmed)
    verify(db, key, "interaction", ACTIVE, body, request["key"])
    duplicate = dict(body, answers=None, dismiss=False)
    check(success(await peer.post(reply, json=duplicate)) == receipt, "device interaction receipt")
    conflict(await peer.post(f"{path}/{uuid4()}/responses", json=body))
    check(len(host.responses) == 1, "interaction dispatched once")


async def versioned(host, db, key, actor, peer, base, operation):
    path = f"{base}/threads/{ACTIVE}"
    version = success(await actor.get(path + "/control"))["inputVersion"]
    other = success(await peer.get(path + "/control"))["inputVersion"]
    check(version != other, "device scoped input")
    body = operation(text="Fixture continuation", inputVersion=version, expectedTurnId=TURN)
    # A peer can look up a receipt but cannot use the original device's
    # input version for a new send. A refusal after admission is durable.
    fresh = dict(body, operationId=str(uuid4()))
    refused = await peer.post(path + "/messages", json=fresh)
    rejected = success(refused)
    check(rejected["state"] == "rejected" and row(db, fresh)["state"] == "rejected", "durable refusal")
    check(success(await actor.post(path + "/messages", json=fresh)) == rejected, "no replay after refusal")
    check(not host.calls("turn/steer"), "foreign input version did not dispatch")
    sent = success(await actor.post(path + "/messages", json=body))
    check(sent["state"] == "confirmed", "versioned message")
    verify(db, key, "message", ACTIVE, body)
    check(success(await peer.post(path + "/messages", json=body)) == sent, "read only device retry")
    conflict(await peer.post(path + "/messages", json=dict(body, inputVersion=other)))
    check(row(db, body)["actor_device"] == actor.headers["X-RC-Device"], "original device")
    check(len(host.calls("turn/steer")) == 1, "versioned message dispatched once")


async def reserved(db, actor, path, body):
    record = row(db, body)
    batch, member = str(uuid4()), str(uuid4())
    db.execute(
        """INSERT INTO central_batches
            (target_id,batch_id,workspace_id,user_id,actor_device,account_scope,origin_epoch,executor_id,
            action,fingerprint,item_count,created_at)
            SELECT target_id,?,workspace_id,user_id,actor_device,account_scope,origin_epoch,?,
            'archive',fingerprint,1,created_at FROM central_operations WHERE operation_id=?""",
        (batch, str(uuid4()), body["operationId"]),
    )
    db.execute(
        """INSERT INTO central_batch_members
            (target_id,batch_id,position,thread_id,operation_id,fingerprint,decision,updated_at)
            VALUES (?,?,0,?,?,?,'skipped',?)""",
        (record["target_id"], batch, SAVED, member, record["fingerprint"], record["updated_at"]),
    )
    for ident in (batch, member):
        attempt = dict(body, operationId=ident)
        conflict(await actor.post(path, json=attempt))
        check(row(db, attempt) is None, "unconsumed batch reservation")
    db.execute("UPDATE central_batches SET account_scope='different' WHERE batch_id=?", (batch,))
    hidden(await actor.post(path, json=dict(body, operationId=member)))


async def legacy(db, key, peer, path, body, receipt):
    # Seed only this disposable Rust database with the pre-migration wire format.
    r = row(db, body)
    fields = [
        r["workspace_id"],
        r["user_id"],
        r["actor_device"],
        r["target_id"],
        "message",
        SAVED,
        None,
        body,
    ]
    wire = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    digest = hmac.digest(key, b"codex-rc:central:operation:" + wire, "sha256").hex()
    db.execute(
        "UPDATE central_operations SET fingerprint=? WHERE operation_id=?", (digest, body["operationId"])
    )
    check(success(await peer.post(path, json=body)) == receipt, "legacy lookup")
    conflict(await peer.post(path, json=dict(body, text=body["text"].strip())))
    check(row(db, body)["fingerprint"] == digest, "legacy receipt unchanged")


async def exercise(host, db, key, actor, peer, outsider, rust):
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    base = f"targets/{target['targetId']}"
    thread = f"{base}/threads/{SAVED}"

    def operation(**fields):
        return {"operationId": str(uuid4()), "connectionEpoch": target["connectionEpoch"], **fields}

    await interactions(host, db, key, actor, peer, base, operation)
    await versioned(host, db, key, actor, peer, base, operation)
    resume = operation()
    resumed = success(await actor.post(thread + "/resume", json=resume))
    verify(db, key, "resume", SAVED, resume)
    duplicate = dict(resume, operationId=resume["operationId"].upper())
    check(success(await peer.post(thread + "/resume", json=duplicate)) == resumed, "canonical operation ID")
    check(sum(c["threadId"] == SAVED for c in host.calls("thread/resume")) == 1, "resume dispatched once")

    create = operation(cwd=host.cwd)
    created = success(await actor.post(base + "/threads", json=create))
    verify(db, key, "create", "", create)
    check(created["threadId"] and created["state"] == "confirmed", "created thread")
    check(
        success(await peer.post(base + "/threads", json=dict(create, directoryToken=None))) == created,
        "create receipt keeps returned thread",
    )
    check(len(host.calls("thread/start")) == 1, "create dispatched once")

    messages = thread + "/messages"
    body = operation(text='  合成消息 🌏 "test"\nfixture  ', expectedTurnId=None)
    duplicate = dict(
        body, text=body["text"].strip(), images=[], files=[], followCurrent=False, inputVersion=None
    )
    posts = await asyncio.gather(actor.post(messages, json=body), peer.post(messages, json=duplicate))
    states = {success(result)["state"] for result in posts}
    check("confirmed" in states and states <= {"confirmed", "submitting"}, "single concurrent submission")
    verify(db, key, "message", SAVED, body)
    original = row(db, body)
    check(original["actor_device"] in {actor.headers["X-RC-Device"], peer.headers["X-RC-Device"]}, "actor")
    other = peer if original["actor_device"] == actor.headers["X-RC-Device"] else actor
    receipt_url = base + "/operations/" + body["operationId"]
    receipt = success(await other.get(receipt_url))
    check(success(await other.post(messages, json=duplicate)) == receipt, "same intent")
    for changes in ({"text": "changed"}, {"expectedTurnId": "changed"}, {"connectionEpoch": str(uuid4())}):
        conflict(await other.post(messages, json=dict(body, **changes)))
    conflict(await other.post(thread + "/resume", json=dict(resume, operationId=body["operationId"])))
    conflict(await other.post(f"{base}/threads/{ACTIVE}/messages", json=body))
    hidden(await outsider.get(receipt_url))
    hidden(await outsider.post(messages, json=body))
    hidden(await outsider.post(messages, json=dict(body, text="changed")))
    check(tuple(row(db, body)) == tuple(original), "unchanged actor, fingerprint and state")
    await reserved(db, actor, messages, body)
    if rust:
        await legacy(db, key, other, messages, body, receipt)
    db.execute(
        "UPDATE central_operations SET account_scope='different' WHERE operation_id=?", (body["operationId"],)
    )
    hidden(await other.get(receipt_url))
    hidden(await other.post(messages, json=body))
    hidden(await other.post(messages, json=dict(body, text="changed")))
    check(
        len(host.calls("turn/start")) == 1 and len(host.calls("turn/steer")) == 1, "message dispatched once"
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with IntentHost(root).listen() as host:
        host.loaded.clear()
        host.saved = {ACTIVE, SAVED}
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            key = (path.parent / "session-key").read_bytes()
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                temporary, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": temporary}))
                async with login(url, cert.parent, temporary, "worker") as owner:
                    await rotate(owner, temporary, password)
                    async with login(url, cert.parent, password, "worker") as peer:
                        await exercise(host, db, key, owner, peer, admin, binary is not None)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "intent, device receipts, scope and no replay", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
