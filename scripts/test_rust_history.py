"""P0-05C/06. Scope, cursor and review invariants on disposable HTTPS and SSH fixtures."""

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

from codex_rc.server.scoped_cursor import ScopedCursor
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import USERS, rotate
from test_rust_admission import Target, refused
from test_rust_delivery import Delivery, disconnect, fixture, message, reconnect
from test_rust_intent import hidden
from test_rust_lifecycle import error


def view(row, *, restricted=False):
    return dict(
        targetId=row["target_id"],
        operationId=row["operation_id"],
        threadId=None if restricted else (row["thread_id"] or None),
        action=row["action"],
        state=row["state"],
        updatedAt=row["updated_at"],
        reviewed=row["reviewed_at"] is not None,
        deleteBlock=None,
    )


async def recent(target, **params):
    data = success(await target.client.get(target.base + "/operations", params=params))
    check(set(data) == {"items"}, "recent has no cursor")
    return data["items"]


async def history(target, client=None, **params):
    data = success(await (client or target.client).get(target.base + "/operation-history", params=params))
    check(set(data) == {"items", "nextCursor"}, "history page")
    return data


def denied(response, status=409, code="HTTP_409"):
    error(response, status)
    check(response.json()["code"] == code, ("expected rejection", code))


async def review(target, peer, other):
    actor, host = target.client, target.host
    resume, body, response = await message(target, 0, "malformed")
    path = target.record(body)
    record = success(response)
    check(
        record == view(target.row(body)) and record["state"] == "unknown" and not record["reviewed"],
        "unknown",
    )
    check(success(await peer.get(path)) == record, "peer exact receipt")
    hidden(await other.get(path))
    hidden(await other.post(path + "/review"))
    denied(await peer.post(target.record(resume) + "/review"), code="WRITE_REJECTED")
    fresh = target.body(text="next synthetic message", expectedTurnId=None)
    refused(await target.message(0, fresh), "WRITE_REJECTED")
    check(target.row(fresh) is None and len(host.calls("turn/start")) == 1, "blocked before review")

    # Both legitimate devices enter the review path before either scope
    # probe completes. Release all native replies together.
    async with host.hold("account/read", [c.post(path + "/review") for c in (actor, peer)]) as tasks:
        check(all(not t.done() for t in tasks) and target.row(body)["reviewed_at"] is None, "review gate")
        host.pause = None
    expected = dict(record, reviewed=True)
    check(all(success(t.result()) == expected for t in tasks), "racing reviewers")
    stamp = target.row(body)["reviewed_at"]
    check(stamp is not None and success(await actor.post(path + "/review")) == expected, "duplicate review")
    check(target.row(body)["reviewed_at"] == stamp, "first review time")
    events = target.db.execute(
        """SELECT device_id, user_id, object_id, outcome FROM audit
       WHERE action='operation.review' AND operation_id=?""",
        (body["operationId"],),
    ).fetchall()
    check(
        len(events) == 1
        and events[0]["device_id"] in {c.headers["X-RC-Device"] for c in (actor, peer)}
        and events[0]["user_id"] == target.row(body)["user_id"]
        and events[0]["object_id"] == target.id
        and events[0]["outcome"] == "success",
        "one review audit",
    )
    check(
        success(await peer.get(path)) == expected and success(await target.message(0, body)) == expected,
        "review never changes the unknown outcome",
    )
    check(len(host.calls("turn/start")) == 1, "no replay")
    async with host.hold("turn/start", [target.message(0, fresh)]) as tasks:
        check(
            (await history(target, state="submitting"))["items"] == [view(target.row(fresh))],
            "live submitting",
        )
        denied(await peer.post(target.record(fresh) + "/review"), code="WRITE_REJECTED")
    check(success(tasks[0].result())["state"] == "confirmed", "new send after review")
    check(
        len(host.calls("turn/start")) == 2 and success(await peer.get(path)) == expected, "only the new write"
    )
    print("PASS concurrent review, first timestamp, audit, release without replay", flush=True)


async def offline(target, peer, other):
    confirmed, body, response = await message(target, 1, "malformed")
    full = success(response)
    path = target.record(body)
    legacy = fixture(target, body, "delete", legacy=True)
    plans = [fixture(target, body, action) for action in ("plan_tool", "plan_release")]
    await disconnect(target)
    check(await history(target) == dict(items=[], nextCursor=None), "no offline enumeration")
    check(not await recent(target) and not await recent(target, threadId=full["threadId"]), "offline recent")
    masked = view(target.row(body), restricted=True)
    check(
        success(await peer.get(path)) == masked and full == dict(masked, threadId=target.host.threads[1]),
        "only exact owner status disclosed",
    )
    hidden(await peer.post(path + "/review"))
    hidden(await peer.get(target.record(confirmed)))
    for plan in plans:
        hidden(await peer.get(target.record(plan)))
        hidden(await peer.post(target.record(plan) + "/review"))
    hidden(await other.get(path))
    hidden(await other.post(path + "/review"))
    old = target.record(legacy)
    check(
        success(await peer.get(old)) == view(target.row(legacy), restricted=True), "legacy delete no details"
    )
    reviewed = success(await peer.post(old + "/review"))
    check(reviewed == view(target.row(legacy), restricted=True) and reviewed["reviewed"], "legacy review")
    await reconnect(target, target.host.account)
    check(success(await peer.get(path)) == full, "original account returns")
    hidden(await peer.get(old))
    check(full in (await history(target, state="unknown"))["items"], "known account history restored")
    check(len(target.host.calls("turn/start")) == 3, "no automatic resubmission")
    print("PASS offline exact receipt masking, restricted reviews and reconnect", flush=True)


def seed(target, source, action, thread, state, stamp, *, foreign=False):
    body = target.body()
    target.db.execute(
        """INSERT INTO central_operations
       (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
        created_at,updated_at,account_scope,origin_epoch,actor_device,executor_id)
       VALUES(?,?,?,?,?,?,'synthetic',?,?,?,?,?,?,?)""",
        (
            target.id,
            source["workspace_id"],
            source["user_id"],
            body["operationId"],
            thread,
            action,
            state,
            stamp,
            stamp,
            "other-fixture" if foreign else source["account_scope"],
            target.epoch,
            source["actor_device"],
            str(uuid4()),
        ),
    )
    return view(target.row(body))


def signer(target, source, key, **params):
    return ScopedCursor(
        key,
        (
            "operation-history",
            source["workspace_id"],
            source["user_id"],
            target.id,
            source["account_scope"],
            target.epoch,
            params.get("threadId"),
            params.get("state"),
        ),
    )


def anchor(row):
    return json.dumps([row["updatedAt"], row["operationId"]])


async def pagination(target, other, peer, outsider, key):
    actor = target.client
    path = target.base + "/operation-history"
    thread, tied, pending = target.host.threads[1:4]
    initial = target.body()
    check(success(await target.resume(0, initial))["state"] == "confirmed", "synthetic source")
    source = target.row(initial)
    rows = [view(source)]
    states = ("confirmed", "rejected", "unknown")
    with target.db:
        target.db.execute("BEGIN IMMEDIATE")
        creates = [seed(target, source, "create", str(uuid4()), "confirmed", 2000.125 + i) for i in range(36)]
        messages = [seed(target, source, "message", thread, states[i % 3], 3000.125 + i) for i in range(36)]
        ties = [seed(target, source, "rename", tied, "confirmed", 4000.125) for _ in range(35)]
        waiting = seed(target, source, "interaction", pending, "awaiting_confirmation", int(time()) + 300.25)
        foreign = seed(target, source, "create", thread, "confirmed", int(time()) + 400.25, foreign=True)
    rows += creates + messages + ties + [waiting]
    rows.sort(key=lambda r: (r["updatedAt"], r["operationId"]), reverse=True)
    check(await recent(target) == creates[::-1][:30], "create-only recent")
    check(await recent(target, threadId=thread) == messages[::-1][:30], "thread-only recent")
    check(await recent(target, threadId=creates[0]["threadId"]) == creates[:1], "created thread receipt")
    hidden(await peer.get(target.record(foreign)))
    hidden(await outsider.get(path))
    hidden(await outsider.get(target.base + "/operations"))
    for state in (*states, "submitting", "awaiting_confirmation"):
        page = await history(target, state=state, limit=100)
        check(page == dict(items=[r for r in rows if r["state"] == state], nextCursor=None), ("state", state))
    filters = dict(threadId=thread, state="rejected")
    filtered = [r for r in rows if r["state"] == "rejected" and r["threadId"] == thread]
    for row in (filtered[0], waiting):
        denied(await peer.post(target.record(row) + "/review"), code="WRITE_REJECTED")
        check(target.row(row)["reviewed_at"] is None, "non-unknown review denied")
    page = await history(target, limit=1, **filters)
    token = page["nextCursor"]
    check(
        page["items"] == filtered[:1]
        and token == signer(target, source, key, **filters).pack(anchor(filtered[0])),
        "Python-compatible filtered cursor",
    )
    hidden(await outsider.get(path, params=dict(filters, cursor=token)))
    continued = await history(target, peer, limit=100, cursor=token, **filters)
    check(continued == dict(items=filtered[1:], nextCursor=None), "cross-device page and new size")
    for changed in (dict(filters, state="unknown"), dict(filters, threadId=tied), {"state": "rejected"}, {}):
        denied(await actor.get(path, params=dict(changed, cursor=token)))
    denied(await actor.get(other.base + "/operation-history", params=dict(filters, cursor=token)))
    for params in (
        {"state": "invalid"},
        {"threadId": ""},
        {"limit": 0},
        {"limit": 101},
        {"cursor": "x" * 4201},
    ):
        denied(await actor.get(path, params=params), 422, "INVALID_REQUEST")
    denied(await actor.get(target.base + "/operations", params={"threadId": ""}), 422, "INVALID_REQUEST")

    first = await history(target)
    signing = signer(target, source, key)
    token = first["nextCursor"]
    check(first["items"] == rows[:30] and token == signing.pack(anchor(rows[29])), "default page signed tie")
    # The reference accepts Python-signed anchors from this isolated store
    # only if both their timestamp and canonical operation ID are valid.
    for raw in (
        json.dumps([float("inf"), rows[0]["operationId"]]),
        json.dumps([1, "not-an-id"]),
        json.dumps([True, rows[0]["operationId"]]),
        json.dumps([1, uuid4().hex]),
    ):
        denied(await actor.get(path, params={"cursor": signing.pack(raw)}))
    inserted = seed(target, source, "rename", tied, "confirmed", waiting["updatedAt"] + 1.0)
    seen = first["items"][:]
    cursor = token
    for limit in (1, 7, 30, 100):
        page = await history(target, peer, limit=limit, cursor=cursor)
        segment = rows[len(seen) : len(seen) + limit]
        check(page["items"] == segment and segment, "stable page after insertion")
        seen.extend(segment)
        cursor = page["nextCursor"]
        check(
            cursor == (signing.pack(anchor(segment[-1])) if len(seen) < len(rows) else None),
            "progressing anchor",
        )
    check(
        seen == rows and (await history(target))["items"] == [inserted] + rows[:29],
        "stable traversal, fresh reload",
    )
    print("PASS recent, filters, exact signed anchors, ties, concurrent insertion", flush=True)

    await target.switch(target.host.account)
    denied(await peer.get(path, params={"cursor": token}))
    check((await history(target))["items"] == [inserted] + rows[:29], "same account new generation")
    token = (await history(target, limit=1))["nextCursor"]
    target.host.account = "alternate-fixture"
    denied(await peer.get(path, params={"cursor": token}))
    check(await history(target) == dict(items=[], nextCursor=None), "changed native identity")
    check(not await recent(target) and not await recent(target, threadId=thread), "changed recent scope")
    hidden(await peer.get(target.record(initial)))
    print("PASS generation and native account invalidate old pages", flush=True)


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Delivery(root / "one").listen() as first, Delivery(root / "two").listen() as second:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (first, second)))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            key = (path.parent / "session-key").read_bytes()
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                temporary, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": temporary}))
                async with login(url, cert.parent, temporary, "worker") as actor:
                    await rotate(actor, temporary, password)
                    async with login(url, cert.parent, password, "worker") as peer:
                        a, b = [
                            Target(
                                actor,
                                h,
                                db,
                                success(await actor.post(ENROLL, json=h.enrollment(remember=False))),
                            )
                            for h in (first, second)
                        ]
                        await review(a, peer, admin)
                        await offline(a, peer, admin)
                        await pagination(b, a, peer, admin, key)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "operation history", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
