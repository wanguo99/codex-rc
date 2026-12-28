"""F08-027/028/030/033. No publication across a moving native identity."""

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
