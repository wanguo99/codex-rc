"""F23-044. Authenticated diagnostics on private SSH fixtures and synthetic journal rows."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic
from uuid import uuid4

from websockets.exceptions import InvalidStatus

from codex_rc.server.operation_capacity import CAPACITY, operation_usage
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, eventually, login, success, workbench
from test_rust_accounts import USERS, rotate
from test_rust_admission import Target, reserve
from test_rust_roles import online
from test_rust_shared_reads import Host, blocked


class DiagnosticHost(Host):
    async def rpc(self, ws, method, params):
        # Obtain an actual scoped receipt via a preflight refusal. A setup
        # request may read the fixture's metadata but never creates a thread.
        if method == "fs/getMetadata":
            return {"isDirectory": False, "isFile": True, "isSymlink": False}
        return await super().rpc(ws, method, params)


async def snapshot(client, *, reads=0, streams=0):
    response = await client.get("diagnostics")
    view = success(response)
    check("x-rc-stub" not in response.headers, "diagnostics placeholder")
    check(view["inFlightReads"] == reads and view["eventStreams"] == streams, "private activity")
    check(view["readLimit"] == 12 and view["eventStreamLimit"] == 12, "owner limits")
    check(view["requestLimitPerMinute"] == 1800 and view["connectionLimit"] == 4, "v2 defaults")
    targets = view["targets"]
    check(all(t["readLimit"] == 4 for t in targets), "target read limit")
    active = sum(t["state"] in ("online", "connecting") for t in targets)
    check(view["activeConnections"] == active, "active count")
    check(client.headers["X-RC-Device"] not in response.text and ACTIVE not in response.text, "private IDs")
    return {t["targetId"]: t for t in targets}


async def events(owner, admin, url, root):
    def stream(client):
        return workbench(client, url, root, client.headers["X-RC-Device"])

    async with AsyncExitStack() as connections:
        for _ in range(4):
            await connections.enter_async_context(stream(owner))
        try:
            async with stream(owner):
                raise AssertionError("device stream cap")
        except InvalidStatus as error:
            check(error.response.status_code == 403, "upgrade refusal")
        await connections.enter_async_context(stream(admin))
        await snapshot(owner, streams=4)
        await snapshot(admin, streams=1)

    async def empty():
        return success(await owner.get("diagnostics"))["eventStreams"] == 0

    await eventually(empty)


async def seed(target):
    body = target.body(cwd=target.host.cwd)
    check(success(await target.create(body))["state"] == "rejected", "fixture refusal")
    db = target.db
    with db:
        reserve(target, body)
        for state, age, previous, reviewed in (
            ("submitting", 11, False, False),
            ("awaiting_confirmation", 75, False, False),
            ("unknown", 10, False, False),
            ("unknown", 12, False, False),
            ("unknown", 1000, True, False),
            ("unknown", 900, False, True),
        ):
            db.execute(
                """INSERT INTO central_operations
                   (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                    created_at,updated_at,reviewed_at,account_scope,origin_epoch,executor_id)
                   SELECT target_id,workspace_id,user_id,?,?,'interaction',fingerprint,?,
                   unixepoch()-?,unixepoch(),CASE WHEN ? THEN unixepoch() END,
                   CASE WHEN ? THEN 'previous-account' ELSE account_scope END,origin_epoch,?
                   FROM central_operations WHERE operation_id=?""",
                (
                    str(uuid4()),
                    str(uuid4()),
                    state,
                    age,
                    reviewed,
                    previous,
                    str(uuid4()),
                    body["operationId"],
                ),
            )
    check(operation_usage(db, target.id) == 11, "batch occupancy")


def counts(view, target, expected=(1, 1, 2)):
    ops = view[target.id]["operations"]
    used = operation_usage(target.db, target.id)
    check(
        (ops["used"], ops["limit"], ops["remaining"]) == (used, CAPACITY, max(0, CAPACITY - used)), "capacity"
    )
    check((ops["submitting"], ops["awaitingConfirmation"], ops["unknown"]) == expected, "scope")
    if expected == (1, 1, 2):
        check(75 <= ops["oldestUnresolvedSeconds"] < 110, "oldest visible operation")
    else:
        check(ops["oldestUnresolvedSeconds"] is None, "hidden age")
    for row in target.db.execute("SELECT * FROM central_operations"):
        for field in ("thread_id", "operation_id", "account_scope", "user_id", "workspace_id"):
            check(not row[field] or row[field] not in str(view), "private operation field")


HIDDEN = (None, None, None)


async def stalled(a, b):
    # Withhold both replies. Two serial half-second probes would miss this
    # deadline, and skipping a probe entirely cannot satisfy wait(1).
    async with blocked(a.host, "account/read", 1) as read, blocked(b.host, "account/read", 1):
        start = monotonic()
        task = read(a.client, "diagnostics")
        async with asyncio.timeout(0.95):
            await asyncio.gather(a.host.wait(1), b.host.wait(1))
            result = success(await task)
        check(monotonic() - start >= 0.45, "identity deadline")
        check(result["inFlightReads"] == 0, "unreleased identity budget")
        view = {t["targetId"]: t for t in result["targets"]}
        for target in (a, b):
            counts(view, target, HIDDEN)
            await target.host.release()


async def busy(a, b, admin):
    async with blocked(a.host, "catalog", 4) as read:
        pages = [read(a.client, a.base + "/threads", {"search": "query-" + str(uuid4())}) for _ in range(4)]
        await a.host.wait(4)
        before = len(a.host.calls("account/read"))
        view = await asyncio.wait_for(snapshot(a.client, reads=4), 1)
        check(view[a.id]["inFlightReads"] == 4 and view[b.id]["inFlightReads"] == 0, "target activity")
        check(len(a.host.calls("account/read")) == before, "busy probe")
        counts(view, a, HIDDEN)
        counts(view, b)
        check(not await snapshot(admin), "administrator scope")
        for _ in pages:
            await a.host.release()
        for page in await asyncio.gather(*pages):
            success(page)


async def exercise(owner, admin, db, hosts):
    links = []
    for host in hosts:
        link = success(await owner.post(ENROLL, json=host.enrollment(False)))
        links.append(Target(owner, host, db, link))
    a, b = links
    check(
        (await owner.get("diagnostics", headers={"X-RC-Device": admin.headers["X-RC-Device"]})).status_code
        == 401,
        "device",
    )
    for path in ("health/live", "health/ready"):
        check(set(success(await owner.get(path))) == {"status"}, "public health")
    await seed(a)
    before = len(b.host.calls("account/read"))
    initial = await snapshot(owner)
    counts(initial, a)
    counts(initial, b, (0, 0, 0))
    check(len(b.host.calls("account/read")) == before, "probe of idle ledger")
    for target in links:
        scan = initial[target.id]["scan"]
        check(
            scan and scan["epoch"] == target.epoch and scan["consecutiveFailures"] == 0,
            "scan health belongs to the current online generation",
        )
    await seed(b)

    def journal():
        return list(db.execute("SELECT * FROM central_operations ORDER BY target_id, operation_id"))

    original = journal()
    await stalled(a, b)
    await busy(a, b, admin)
    for target in links:
        counts(await snapshot(owner), target)
    check(journal() == original, "diagnostics reconciled journal")
    with db:
        db.execute(
            "UPDATE central_operations SET reviewed_at=unixepoch() WHERE target_id=? AND state='unknown'",
            (a.id,),
        )
    view = await snapshot(owner)
    check(view[a.id]["operations"]["unknown"] == 0, "reviewed unknown")
    success(await owner.post(a.base + "/disconnect", json={"connectionEpoch": a.epoch}))
    before = len(a.host.calls("account/read"))
    counts(await snapshot(owner), a, HIDDEN)
    check(len(a.host.calls("account/read")) == before, "offline probe")
    b.host.account = "another-fixture"
    counts(await snapshot(owner), b, HIDDEN)
    # An explicit, verified new principal has zero matching operations.
    # This is distinct from the unknown identity during a live account change.
    check(len(a.host.auth) == 1, "unrequested reconnect")
    a.host.account = "replacement-account"
    await online(owner, a.host, a.id)
    counts(await snapshot(owner), a, (0, 0, 0))
    async with blocked(a.host, "account/read", 1) as read:
        task = read(owner, "diagnostics")
        await a.host.wait(1)
        with db:
            db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (a.id,))
        await a.host.release()
        reply = await task
        check(reply.status_code == 200 and a.id not in reply.text, "revocation during identity read")
    check(a.id not in await snapshot(owner), "read-only grant included")
    for host in hosts:
        check(
            len(host.auth) == (2 if host is a.host else 1) and not host.unexpected,
            "recovery or unsupported method",
        )
        for method in ("thread/resume", "thread/start", "turn/start", "turn/steer", "turn/interrupt"):
            check(not host.calls(method), f"unexpected {method}")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with DiagnosticHost(root / "a").listen() as a, DiagnosticHost(root / "b").listen() as b:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (a, b)))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            service as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        ):
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                password = secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": password}))
                async with login(url, cert.parent, password, "worker") as owner:
                    await rotate(owner, password, secrets.token_urlsafe(24))
                    await events(owner, admin, url, cert.parent)
                    await exercise(owner, admin, db, (a, b))
    print(
        "PASS",
        "Rust" if binary else "Python",
        "F23-044 diagnostic counts, identity deadline, busy and private streams",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
