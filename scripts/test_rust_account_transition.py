"""F07-013/041, F08-027/028/030/033. No publication across a moving native identity."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic
from uuid import uuid4

from websockets.exceptions import ConnectionClosed

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_device_switch import closed
from test_rust_native_identity import WorkspaceHost


def notification(mode, **extra):
    return json.dumps(
        {
            "method": "account/updated",
            "params": {"reason": "workspaceRoutingReady", "authMode": mode},
            **extra,
        }
    )


class Announcing(WorkspaceHost):
    changes = 3
    managed = True
    evidence = "valid"

    @property
    def sockets(self):
        return self.clients

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("limit") == 1 and params.get("useStateDbOnly"):
            check(params["currentAccountOnly"] and not params["archived"], "catalog proof scope")
            # These notifications alone must never invalidate a proof.
            for mode in ("chatgpt", "chatgptAuthTokens"):
                await ws.send(notification(mode))
            if self.changes:
                self.changes -= 1
                await ws.send(json.dumps({"method": "account/updated", "params": {}}))
                return {"data": []}
        if method == "account/read" and self.evidence == "missing":
            return {"requiresOpenaiAuth": True}  # missing account is not explicit logout
        value = await super().rpc(ws, method, params)
        if method == "accountSession/list":
            row = value["sessions"][-1]
            if self.evidence == "many":
                value["sessions"].append(row.copy())
            elif self.evidence == "mismatch":
                row["userId"] = "other"
            elif self.evidence == "blank":
                row["selectedWorkspaceAccountId"] = "  "
            elif self.evidence == "unselected":
                value["activeSessionId"] = "other"
            elif self.evidence == "timeout":
                await asyncio.sleep(3.6)
        return value

    def checked_pages(self):
        return sum(p.get("limit") == 1 and bool(p.get("useStateDbOnly")) for p in self.calls("thread/list"))


async def exercise(host, client, db):
    host.loaded.clear()
    denied = await client.post(ENROLL, json=host.enrollment())
    check(
        denied.status_code == 409
        and denied.json()["code"] == "HTTP_409"
        and "账号状态持续变化" in denied.json()["detail"],
        "continuous transitions",
    )
    await closed(host)
    check(len(host.auth) == 1 and host.checked_pages() == 3, "bounded retries")
    check(not success(await client.get("targets"))["items"], "no stale target")
    for table in ("approved_bindings", "target_passwords", "connection_attempts"):
        check(
            db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, "no partial credential or attempt"
        )

    host.changes = 1
    target = success(await client.post(ENROLL, json=host.enrollment(False)))
    check(target["catalogEmpty"] is False, "stale empty page discarded")
    check(host.checked_pages() == 5 and len(host.auth) == 2 and len(host.paths) == 2, "single retry")
    check(not host.calls("thread/resume"), "history inert")
    epoch = target["connectionEpoch"]
    base = "targets/" + target["targetId"]
    path = base + "/threads/" + ACTIVE + "/resume"
    status = base + "/status"
    (primary,) = host.clients
    for mode in ("chatgptAuthTokens", "chatgpt"):
        await primary.send(notification(mode))

    def body():
        return {"operationId": str(uuid4()), "connectionEpoch": epoch}

    for kind in ("missing", "many", "mismatch", "blank", "unselected", "timeout"):
        host.evidence = kind
        op = body()
        start = monotonic()
        result = await client.post(path, json=op, timeout=8)
        duration = monotonic() - start
        check(
            result.status_code == 409 and result.json().get("code") == "NATIVE_IDENTITY_UNAVAILABLE",
            (kind, result.status_code, result.json().get("code")),
        )
        if kind == "timeout":
            check(2.8 < duration < 4, "managed identity deadline")
        check(not host.calls("thread/resume"), "ambiguous principal dispatched")
        check(
            not db.execute(
                "SELECT 1 FROM central_operations WHERE operation_id=?", (op["operationId"],)
            ).fetchone(),
            "journal entry without authority",
        )
        check(success(await client.get(status))["connectionEpoch"] == epoch, "ambiguity is not a change")

    host.evidence = "valid"
    op = body()
    receipt = success(await client.post(path, json=op))
    check(receipt["state"] == "confirmed" and len(host.calls("thread/resume")) == 1, "verified manual resume")
    link = base + "/operations/" + op["operationId"]
    host.evidence = "many"
    concealed = await client.get(link)
    check(concealed.status_code == 404 and ACTIVE not in concealed.text, "receipt requires fresh identity")
    host.evidence = "valid"
    check(success(await client.get(link))["state"] == "confirmed", "restored identity")
    check(success(await client.get(status))["connectionEpoch"] == epoch, "routing ready preserves epoch")
    await primary.send(notification("apiKey"))
    try:
        await primary.send(notification("chatgpt"))
    except ConnectionClosed:
        pass

    async def retired():
        state = success(await client.get(status))
        return (
            state["state"] == "failed"
            and state["errorCode"] == "codex_account_changed"
            and state["connectionEpoch"] is None
        )

    await eventually(retired)
    await closed(host)
    check(not host.responses and not host.calls("turn/start"), "no automatic answers or turns")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Announcing(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as client:
                await rotate(client, initial, secrets.token_urlsafe(24))
                await exercise(host, client, db)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "moving account, managed identity, writes and receipts",
        flush=True,
    )


class PublicationHost(WorkspaceHost):
    blocker = None

    @property
    def sockets(self):
        return self.clients

    async def rpc(self, ws, method, params):
        value = await super().rpc(ws, method, params)
        if method == "account/read" and self.blocker is not None:
            self.blocker.execute("BEGIN IMMEDIATE")
            self.blocker = None
            self.locked.set()
        return value


async def publication(host, client, db, expected):
    changed = expected is not None
    revoked = expected == "authorization_changed"
    host.loaded.clear()
    first = success(await client.post(ENROLL, json=host.enrollment(False)))
    target = first["targetId"]
    base = "targets/" + target
    success(await client.post(base + "/disconnect", json={"connectionEpoch": first["connectionEpoch"]}))
    await closed(host)

    host.frames.clear()
    credential = host.enrollment(True)["credential"]
    operation = credential["operationId"]
    host.locked = asyncio.Event()
    host.blocker = db
    try:
        response = await client.post(base + "/connect", json=credential)
        check(response.status_code == 202, ("explicit reconnect", response.status_code))
        pending = success(response)
        epoch = pending["connectionEpoch"]
        check(pending["state"] == "connecting" and pending["operationId"] == operation, "admitted operation")
        check(epoch and epoch != first["connectionEpoch"], "fresh admission epoch")
        await asyncio.wait_for(host.locked.wait(), 5)
        (ws,) = host.clients
        # Ping orders frames on the native stream. Allow the verifier to seal
        # the reply and reach the blocked publication transaction.
        async with asyncio.timeout(2):
            pong = await ws.ping()
            await pong
            await asyncio.sleep(0.18)
            if changed:
                host.workspace = "second"
                await host.broadcast({"method": "account/updated", "params": {}})
            else:
                await ws.send(notification("chatgpt"))
            pong = await ws.ping()
            await pong
        if revoked:
            # The same writer commits a real grant change before publication.
            cursor = db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (target,))
            check(cursor.rowcount == 1, "synthetic grant")
            db.commit()
    finally:
        host.blocker = None
        db.rollback()

    async def settled():
        view = success(await client.get(base + "/status"))
        check(view["operationId"] == operation, "reconnect operation replaced")
        return view if view["state"] != "connecting" else None

    def attempts():
        return db.execute(
            """SELECT verified_at IS NOT NULL,error_code FROM connection_attempts
               WHERE target_id=? AND operation_id=?""",
            (target, operation),
        ).fetchall()

    if revoked:

        async def recorded():
            (row,) = attempts()
            return row[1]

        code = await eventually(recorded)
        check((await client.get(base + "/status")).status_code == 404, "revoked target visible")
    else:
        result = await eventually(settled)
        code = result["errorCode"]
        if changed:
            check(result["state"] == "failed" and result["connectionEpoch"] is None, "stale proof published")
        else:
            check(result["state"] == "online" and result["connectionEpoch"] == epoch, "routing ready epoch")
    if changed:
        await closed(host)
        check(len(host.calls("account/read")) == 1, "retired proof must not restart verification")
    audit = db.execute(
        "SELECT operation_id,outcome FROM audit WHERE action='target.connect' AND object_id=?", (target,)
    ).fetchall()
    check(attempts() == [(not changed, code)], "reconnect verification record")
    check(audit == ([(operation, code)] if changed else []), "reconnect failure audit")
    saved = db.execute("SELECT COUNT(*) FROM target_passwords WHERE target_id=?", (target,)).fetchone()
    check(saved == (int(not changed),), "password publication")
    check(len(host.auth) == 2 and not host.responses, "no replay")
    check(not host.calls("thread/resume") and not host.calls("turn/start"), "no resume or turns")
    safe = code if code in (None, "authorization_changed", "codex_account_changed") else "other"
    check(code == expected, ("publication error", expected, safe))


async def run_publication(root, binary, expected):
    port = free_port()
    check(port not in (7002, 8001), "reserved port")
    async with PublicationHost(root).listen() as host:
        with start_rust(root, port, binary) as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as client:
                await rotate(client, initial, secrets.token_urlsafe(24))
                await publication(host, client, db, expected)
    print("PASS Rust reconnect publication", expected or "routing ready", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    if args.binary:
        for expected in (None, "authorization_changed", "codex_account_changed"):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run_publication(Path(tmp), args.binary.resolve(strict=True), expected))
    finish()
