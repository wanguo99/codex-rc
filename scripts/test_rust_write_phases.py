"""P0-05C. Compare operation refusal stages using only disposable loopback targets."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID, uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_admission import Target
from test_rust_intent import IntentHost

REFUSED = ("before_dispatch", "correct")
UNCERTAIN = ("unverified", "reconcile")


class Host(IntentHost):
    def __init__(self, root):
        super().__init__(root)
        self.loaded.clear()
        self.threads = [ACTIVE, SAVED]
        self.saved = set(self.threads)
        self.private = secrets.token_hex(16)
        self.fail_identity = False
        self.fault = None
        self.disconnected = False
        self.ids = set()

    async def handle(self, ws):
        class Gate:
            async def __aiter__(gate):
                async for raw in ws:
                    gate.method = json.loads(raw).get("method")
                    yield raw

            async def send(gate, data):
                if gate.method == "turn/start" and self.fault == "disconnect":
                    check(
                        json.loads(data)["result"]["turn"]["status"] == "inProgress",
                        "native turn not started",
                    )
                    await ws.close(code=1011)
                    self.disconnected = True
                    return
                if gate.method == "account/read" and self.fail_identity:
                    data = json.dumps(
                        {
                            "id": json.loads(data)["id"],
                            "error": {"code": -32001, "message": self.private},
                        }
                    )
                await ws.send(data)

        await super().handle(Gate())

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "thread/resume" and self.fault == "receipt":
            self.fail_identity = True
        return result

    def error(self, response, status, code, stage):
        error = response.json()
        check(
            response.status_code == status and error.get("code") == code,
            (status, code, response.status_code, error.get("code")),
        )
        fields = {"requestId", "code", "detail"}
        if stage:
            fields |= {"phase", "nextAction"}
            check((error.get("phase"), error.get("nextAction")) == stage, (code, "stage"))
        check(set(error) == fields and error["detail"] and self.private not in response.text, "unsafe error")
        request = UUID(error["requestId"])
        check(request.version == 4 and request not in self.ids, "missing or reused request ID")
        self.ids.add(request)


async def admission(target, outsider):
    host, db = target.host, target.db
    client, path = target.client, target.thread(1) + "/messages"
    body = target.body(text=host.private, expectedTurnId=None)
    for route, payload in (
        (target.base + "/threads", target.body(cwd="/project")),
        (target.thread(1) + "/resume", target.body()),
        (path, body),
        (
            target.thread(1) + f"/interactions/{uuid4()}/responses",
            target.body(choice="decline", contextVersion="0" * 64),
        ),
    ):
        request = client.build_request("POST", route, json=payload)
        request.headers.pop("cookie", None)
        request.headers.pop("X-RC-Device", None)
        host.error(await client.send(request), 401, "AUTH_REQUIRED", UNCERTAIN)
    wrong = {"X-RC-Device": str(uuid4())}
    malformed = dict(body, unexpected=True)
    host.error(await client.post(path, json=malformed, headers=wrong), 422, "INVALID_REQUEST", REFUSED)
    host.error(await client.post(path, json=body, headers=wrong), 401, "AUTH_REQUIRED", UNCERTAIN)
    host.error(await outsider.post(path, json=body), 404, "HTTP_404", UNCERTAIN)
    host.error(
        await client.post(path, headers={"Origin": "https://invalid.example"}, json=body),
        403,
        "HTTP_403",
        None,
    )
    host.error(await target.create(target.body(cwd="")), 422, "INVALID_REQUEST", REFUSED)
    host.error(
        await target.resume(1, dict(target.body(), connectionEpoch="stale")), 409, "STALE_SCOPE", REFUSED
    )
    long_thread = target.base + "/threads/" + "a" * 129 + "/resume"
    host.error(await client.post(long_thread, json=target.body()), 422, "WRITE_REJECTED", REFUSED)
    host.fail_identity = True
    try:
        host.error(await target.message(1, body), 409, "NATIVE_IDENTITY_UNAVAILABLE", REFUSED)
    finally:
        host.fail_identity = False
    db.execute("""CREATE TRIGGER refuse_insert BEFORE INSERT ON central_operations
        BEGIN SELECT RAISE(ABORT, 'private test failure'); END""")
    try:
        host.error(await target.message(1, body), 503, "HTTP_503", UNCERTAIN)
    finally:
        db.execute("DROP TRIGGER refuse_insert")
    check(db.execute("SELECT count(*) FROM central_operations").fetchone()[0] == 0, "unexpected admission")
    check(not host.calls("thread/start") and not host.calls("turn/start"), "unexpected dispatch")


async def interaction(target):
    host, client = target.host, target.client
    success(await target.resume(0, target.body()))
    base = target.thread(0) + "/interactions"

    async def pending():
        return success(await client.get(base))["pending"]

    req = (await eventually(pending))[0]
    path = f"{base}/{req['key']}/responses"
    missing = target.body(choice="decline")
    host.error(await client.post(path, json=missing), 422, "INTERACTION_VERSION_REQUIRED", REFUSED)
    check(not target.row(missing), "invalid request registered")
    stale = dict(missing, contextVersion="0" * 64)
    host.error(await client.post(path, json=stale), 409, "INTERACTION_CHANGED", REFUSED)
    check(target.row(stale)["state"] == "rejected", "missing rejected receipt")
    original = success(await client.get(target.record(stale)))
    check(success(await client.post(path, json=stale)) == original, "rejected replay")
    corrected = dict(stale, contextVersion=req["contextVersion"])
    host.error(await client.post(path, json=corrected), 409, "OPERATION_ID_CONFLICT", UNCERTAIN)
    # Receipt review is not a native write, even when it returns WRITE_REJECTED.
    host.error(await client.post(target.record(stale) + "/review"), 409, "WRITE_REJECTED", None)
    check(not host.responses and (await pending())[0]["key"] == req["key"], "interaction submitted")


async def delivery(target):
    host, client = target.host, target.client
    body = target.body()
    host.fault = "receipt"
    try:
        host.error(await target.resume(1, body), 404, "HTTP_404", UNCERTAIN)
    finally:
        host.fail_identity = False
        host.fault = None
    record = success(await client.get(target.record(body)))
    check(record["state"] == "confirmed" and success(await target.resume(1, body)) == record, "lost receipt")
    check(sum(p["threadId"] == SAVED for p in host.calls("thread/resume")) == 1, "duplicate resume")
    message = target.body(text=host.private, expectedTurnId=None)
    host.fault = "disconnect"
    lost = success(await target.message(1, message))
    check(lost["state"] == "unknown" and lost["threadId"] is None, "lost reply classified as refused")
    check(success(await client.get(target.record(message))) == lost, "unknown receipt missing")
    check(success(await target.message(1, message)) == lost, "redelivery after disconnect")
    check(host.disconnected and len(host.calls("turn/start")) == 1, "missing disconnect or duplicate message")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Host(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                first = secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": first}))
                async with login(url, cert.parent, first, "worker") as client:
                    await rotate(client, first, secrets.token_urlsafe(24))
                    target = Target(
                        client, host, db, success(await client.post(ENROLL, json=host.enrollment(False)))
                    )
                    await admission(target, admin)
                    await interaction(target)
                    await delivery(target)
    print("PASS", "Rust" if binary else "Python", len(host.ids), "phase checks, no replay", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
