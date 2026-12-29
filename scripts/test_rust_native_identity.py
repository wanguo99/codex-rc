"""F08-029/035/043. Workspace isolation, retirement and ordered cursors on isolated SSH."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, TURN, eventually, login, success, workbench
from test_rust_accounts import rotate
from test_rust_intent import IntentHost, hidden

CHANGED = "codex_account_changed"


class WorkspaceHost(IntentHost):
    workspace = "first"
    managed = False

    async def rpc(self, ws, method, params):
        if method == "account/read":
            check(params == {"refreshToken": False}, "unexpected refresh")
            account = {"account": {"type": "chatgpt"}, "userId": self.account}
            if not self.managed:
                account["workspaceRouting"] = {"chatgptAccountId": self.workspace}
            return account
        if method == "accountSession/list":
            check(self.managed and params == {"refreshWorkspaceMetadata": False}, "unexpected lookup")
            return {
                "activeSessionId": "chosen",
                "sessions": [
                    {"sessionId": "other", "isActive": False, "userId": "ignored"},
                    {
                        "sessionId": "chosen",
                        "isActive": True,
                        "userId": self.account,
                        "selectedWorkspaceAccountId": self.workspace,
                    },
                ],
            }
        return await super().rpc(ws, method, params)


async def event(ws, kind):
    async with asyncio.timeout(6):
        async for raw in ws:
            value = json.loads(raw)
            if value["type"] == kind:
                return value
    raise AssertionError("lost workspace")


def check_retirements(path, target, operations, *, rust):
    first, second, restored = operations
    check(len(set(operations)) == 3, "distinct connection operations")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        attempts = db.execute(
            """SELECT operation_id,error_code,verified_at IS NOT NULL
               FROM connection_attempts WHERE target_id=? ORDER BY rowid""",
            (target,),
        ).fetchall()
        audit = db.execute(
            """SELECT operation_id,outcome FROM audit
               WHERE action='target.connect' AND object_id=? ORDER BY seq""",
            (target,),
        ).fetchall()
    check(
        attempts == [(first, CHANGED, 1), (second, CHANGED, 1), (restored, None, 1)],
        "only the two retired workspace operations failed",
    )
    if rust:
        check(audit == [(first, CHANGED), (second, CHANGED)], "one retirement audit per old operation")
    else:
        # Python omits operation_id here. Each failure must fall between two verified connections.
        online, failed = (None, "success"), (None, CHANGED)
        check(audit == [online, failed, online, failed, online], "one retirement per workspace switch")


async def exercise(host, client, url, root, path, *, rust):
    # Create the receipt by explicitly attaching an unloaded test thread.
    host.loaded.clear()
    target = success(await client.post(ENROLL, json=host.enrollment(False)))
    ident = target["targetId"]
    epoch = target["connectionEpoch"]
    base = "targets/" + ident
    status = base + "/status"
    body = {"operationId": str(uuid4()), "connectionEpoch": epoch}
    receipt = base + "/operations/" + body["operationId"]
    check(
        success(await client.post(base + "/threads/" + ACTIVE + "/resume", json=body))["state"]
        == "confirmed",
        "synthetic resume",
    )
    check(success(await client.get(receipt))["operationId"] == body["operationId"], "visible operation")

    async def active():
        result = success(await client.get(base + "/active-threads"))
        return next((v for v in result["threads"] if v["id"] == ACTIVE and v["attached"]), None)

    await eventually(active)
    device = client.headers["X-RC-Device"]
    async with workbench(client, url, root, device) as ws:
        before = (await event(ws, "targets.changed"))["targets"][ident]
        check(before["epoch"] == epoch, "original epoch")
        await host.emit("thread/settings/updated", threadSettings={"model": "simulated", "effort": "high"})
        async with asyncio.timeout(6):
            while True:
                control = (await event(ws, "targets.changed"))["targets"][ident]["revision"]
                if control > before["revision"]:
                    break
        row = await active()
        check(row["model"] == "simulated" and row["reasoningEffort"] == "high", "updated settings")
        check(success(await client.get(base + "/pending"))["revision"] >= control, "control revision")
        await ws.send(
            json.dumps(
                {
                    "type": "transcript.subscribe",
                    "subscription": 1,
                    "scope": {"target": ident, "epoch": epoch, "threadId": ACTIVE},
                }
            )
        )
        snapshot = await event(ws, "transcript.live")
        check(snapshot["reset"] and snapshot["turns"][0]["items"][0]["text"] == "Fixture reply", "snapshot")
        await host.emit("item/agentMessage/delta", turnId=TURN, itemId="answer", delta=" appended")
        change = await event(ws, "transcript.live")
        check(not change["reset"] and change["turns"][0]["items"][0]["delta"] == " appended", "delta")
        revision = success(await client.get(base + "/pending"))["revision"]
        check(revision > control, "text advances notification sequence")
        await host.broadcast(
            {
                "method": "account/updated",
                "params": {"reason": "workspaceRoutingReady", "authMode": "chatgpt"},
            }
        )

        async def routed():
            return success(await client.get(base + "/pending"))["revision"] > revision

        await eventually(routed)
        async with workbench(client, url, root, device) as observer:
            view = (await event(observer, "targets.changed"))["targets"][ident]
            check(view["epoch"] == epoch and view["revision"] == control, "unchanged control revision")
        check(success(await client.get(receipt))["state"] == "confirmed", "same workspace")
    check(not host.calls("accountSession/list"), "direct account preferred")
    operations = [target["operationId"]]

    async def switch(workspace):
        direction = f"{host.workspace} -> {workspace}"
        host.workspace = workspace
        await host.broadcast({"method": "account/updated", "params": {}})

        async def read_status():
            response = await client.get(status)
            check(response.status_code == 200, (direction, "connection status", response.status_code))
            return success(response)

        async def retired():
            value = await read_status()
            return value["state"] == "failed" and value["connectionEpoch"] is None and value

        old = await eventually(retired)
        code = old["errorCode"]
        safe_code = code if code in (CHANGED, "authorization_changed", "codex_connection_lost") else "other"
        check(code == CHANGED, (direction, "old account invalidated", safe_code))
        check(old["operationId"] == operations[-1], (direction, "retired operation"))
        credential = host.enrollment(False)["credential"]
        result = await client.post(base + "/connect", json=credential)
        check(result.status_code == 202, (direction, "explicit reconnect", result.status_code))

        async def ready():
            value = await read_status()
            return value["state"] == "online" and value["connectionEpoch"] and value

        online = await eventually(ready)
        check(online["operationId"] == credential["operationId"], (direction, "reconnected operation"))
        operations.append(online["operationId"])
        return online["connectionEpoch"]

    host.managed = True
    replacement = await switch("second")
    check(replacement != epoch, "new workspace epoch")
    hidden(await client.get(receipt))
    check(bool(host.calls("accountSession/list")), "managed lookup")
    restored = await switch("first")
    check(restored not in (epoch, replacement), "third epoch")
    check(success(await client.get(receipt))["state"] == "confirmed", "same verified account across epochs")
    check(not host.calls("turn/start") and not host.responses and not host.unexpected, "read-only changes")
    check_retirements(path, ident, operations, rust=rust)


async def run(root, binary, dist):
    port = free_port()
    check(port not in (7002, 8001), "reserved port")
    url = f"https://127.0.0.1:{port}"
    async with WorkspaceHost(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path):
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                await exercise(host, admin, url, cert.parent, path, rust=binary is not None)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "control and text, direct and managed workspace switch",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
