"""P0-04E. Exercise the last account check and old operation intents on disposable HTTPS/SSH."""

import argparse
import asyncio
from base64 import b64encode
from contextlib import asynccontextmanager, closing
from io import BytesIO
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from types import SimpleNamespace
from uuid import uuid4

from PIL import Image

from codex_rc.server.controls import InteractionBody, MessageBody
from codex_rc.server.operation_journal import OperationJournal
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_admission import Host, Target, refused
from test_rust_intent import conflict, hidden, verify
from test_rust_roles import online


class GuardHost(Host):
    armed = False
    transport = None
    parallel = False

    async def rpc(self, ws, method, params):
        if self.armed and method == "fs/getMetadata":
            self.transport = ws
        if self.armed and method == "account/read" and ws is self.transport:
            self.pause = method
            self.armed = False
        if self.held:
            self.pause = None
            if ws is self.transport:
                if method == "account/read":
                    self.other_probe = True
                if method == "turn/start" and self.other_probe:
                    self.parallel = True
        return await super().rpc(ws, method, params)

    @asynccontextmanager
    async def gate(self, target, body, status=404):
        # Hold just the first account reply after the directory check on
        # this transport. Keep processing all other frames, including reads.
        self.armed = True
        self.transport = None
        self.parallel = self.other_probe = False
        before = len(self.calls("thread/start"))
        async with self.hold(None, [target.create(body)]) as tasks:
            check(len(self.held) == 1 and self.held[0][0] is self.transport, "held one account/read")
            check(target.row(body)["state"] == "submitting", "registered at final account check")
            check(len(self.calls("thread/start")) == before, "early submission")
            yield tasks[0]
        check(len(self.calls("thread/start")) == before, "write despite invalid guard")
        response = tasks[0].result()
        data = response.json()
        actual = (response.status_code, data.get("code"), data.get("phase"), data.get("nextAction"))
        if status == 200:
            check(
                response.status_code == 200 and data.get("state") == "rejected", ("temporary refusal", actual)
            )
        else:
            check(
                actual == (status, f"HTTP_{status}", "unverified", "reconcile"), ("guard rejection", actual)
            )
            check("threadId" not in data and "operationId" not in data, "no stale receipt")
        check(target.row(body)["state"] == "rejected", "durable guard rejection")


async def revocations(target, peer, key):
    host, db = target.host, target.db
    device = target.client.headers["X-RC-Device"]
    check(device != peer.headers["X-RC-Device"], "independent devices")
    body, second = target.body(cwd=host.cwd), target.body(text="parallel", expectedTurnId=None)
    async with host.gate(target, body, 403) as first:
        async with asyncio.timeout(4):
            receipt = success(await peer.post(target.thread(0) + "/messages", json=second))
        check(
            receipt["state"] == "confirmed"
            and target.row(second)["actor_device"] == peer.headers["X-RC-Device"]
            and host.parallel
            and not first.done(),
            "independent same-transport write",
        )
        check(
            target.row(body)["actor_device"] == device and target.row(body)["state"] == "submitting",
            "held original",
        )
        db.execute("UPDATE devices SET revoked_at=unixepoch() WHERE id=?", (device,))
    verify(db, key, "message", host.threads[0], second)
    explicit = dict(second, images=[], files=[], followCurrent=False, inputVersion=None)
    check(
        success(await peer.post(target.thread(0) + "/messages", json=explicit)) == receipt, "default fields"
    )
    target.client = peer
    check(success(await peer.get(target.record(second))) == receipt, "peer remains confirmed")
    check(success(await target.create(body))["state"] == "rejected", "peer sees blocked request")
    check(len(host.calls("turn/start")) == 1, "peer dispatched once")

    body = target.body(cwd=host.cwd)
    async with host.gate(target, body):
        since = asyncio.get_running_loop().time()
        db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (target.id,))
    db.execute("UPDATE target_grants SET role='owner' WHERE target_id=?", (target.id,))
    elapsed = asyncio.get_running_loop().time() - since
    retry = await target.create(body)
    current = success(await peer.get(target.base + "/status"))
    if retry.status_code != 200:
        print(
            "Short grant change",
            round(elapsed, 3),
            "seconds",
            current["state"],
            retry.status_code,
            flush=True,
        )
    check(success(retry)["state"] == "rejected", "restored grant cannot replay")
    check(current["state"] == "online" and current["connectionEpoch"] == target.epoch, "same live epoch")
    check(not host.calls("thread/start"), "no unauthorized write")
    print("PASS concurrent devices on one transport and last-moment revocations", flush=True)


async def retired_grant(target, operation):
    # Hold the downgrade until the independent owner monitor has both
    # closed the transport and recorded why. Do not poll an unauthorized API.
    host, db = target.host, target.db
    body = target.body(cwd=host.cwd)
    async with host.gate(target, body):
        changed = db.execute(
            "UPDATE target_grants SET role='read' WHERE target_id=? AND role='owner'", (target.id,)
        )
        check(changed.rowcount == 1, "one owner grant suspended")

    async def retired():
        return (
            not host.channels
            and db.execute(
                "SELECT 1 FROM connection_attempts WHERE target_id=? AND operation_id=? AND error_code='authorization_changed'",
                (target.id, operation),
            ).fetchone()
        )

    await eventually(retired)
    restored = db.execute(
        "UPDATE target_grants SET role='owner' WHERE target_id=? AND role='read'", (target.id,)
    )
    check(restored.rowcount == 1, "one owner grant restored")
    status = success(await target.client.get(target.base + "/status"))
    check(
        status["state"] == "failed"
        and status["operationId"] == operation
        and status["errorCode"] == "authorization_changed"
        and status["connectionEpoch"] is None,
        "retired epoch stays closed",
    )
    hidden(await target.create(body))
    hidden(await target.client.get(target.record(body)))
    check(not host.channels and len(host.auth) == 1, "no reconnect from receipt checks")
    check(target.row(body)["state"] == "rejected", "retired operation stays rejected")
    target.epoch = (await online(target.client, host, target.id))["connectionEpoch"]
    check(target.epoch and target.epoch != body["connectionEpoch"], "explicitly reconnected")
    check(success(await target.create(body))["state"] == "rejected", "reconnect cannot replay")
    check(not host.calls("thread/start"), "no creation after grant retirement")
    print("PASS retired grant hides receipts until explicit reconnection", flush=True)


async def unavailable_guard(target):
    host = target.host
    unavailable = target.body(cwd=host.cwd)
    async with host.gate(target, unavailable, 200) as task:
        ws, raw = host.held[0]
        host.held[0] = (
            ws,
            json.dumps(
                {"id": json.loads(raw)["id"], "error": {"code": -32000, "message": "identity unavailable"}}
            ),
        )
    check(success(await target.create(unavailable)) == success(task.result()), "temporary error is durable")
    check(
        success(await target.resume(1, target.body()))["state"] == "confirmed", "reusable guard after error"
    )
    late = target.body(cwd=host.cwd)
    start = asyncio.get_running_loop().time()
    async with host.gate(target, late, 200) as task:
        # The operation scope budget expires at five seconds. Leave the
        # socket healthy and deliver the valid reply only after rejection.
        await asyncio.wait_for(asyncio.shield(task), 8)
        check(asyncio.get_running_loop().time() - start >= 4, "unexpected identity timeout")
    check(success(await target.create(late)) == success(task.result()), "late account reply ignored")
    check(success(await target.resume(2, target.body()))["state"] == "confirmed", "same epoch after timeout")
    check(not host.calls("thread/start"), "no timed out write")
    print("PASS temporary account errors, identity timeout and delayed reply", flush=True)


async def changes(target):
    host = target.host
    account = host.account
    for event in (False, True):
        body = target.body(cwd=host.cwd)
        async with host.gate(target, body) as task:
            ws, raw = host.held[0]
            if event:
                await ws.send(json.dumps({"method": "account/updated", "params": {}}))
                host.held.clear()
                await asyncio.wait_for(asyncio.shield(task), 4)
            else:
                host.account = "changed-fixture"
                frame = json.loads(raw)
                frame["result"]["userId"] = host.account
                host.held[0] = ws, json.dumps(frame)
        hidden(await target.client.get(target.record(body)))
        success(await target.client.post(target.base + "/disconnect", json={}))
        host.account = account
        target.epoch = (await online(target.client, host, target.id))["connectionEpoch"]
        check(target.epoch != body["connectionEpoch"], "retired transport")
        check(success(await target.create(body))["state"] == "rejected", "no replay on new connection")
    check(not host.calls("thread/start"), "stale write")
    print("PASS changed native identity with and without notification", flush=True)


async def signed(target, key):
    async def browse(directory=None):
        return success(
            await target.client.post(
                target.base + "/directory-tree",
                json={"connectionEpoch": target.epoch, "directory": directory},
            )
        )

    home = await browse()
    choice = next(item["token"] for item in home["items"] if item["name"] == "workspace")
    page = await browse(choice)
    check(page["selectionToken"] and page["cwd"] == target.host.cwd, "signed directory")
    body = target.body(cwd=page["cwd"], directoryToken=page["selectionToken"])
    receipt = success(await target.create(body))
    check(receipt["state"] == "confirmed", "new request after guard cleanup")
    verify(target.db, key, "create", "", body)
    check(success(await target.create(body)) == receipt, "same directory token")
    conflict(await target.create(dict(body, directoryToken=None)))
    check(len(target.host.calls("thread/start")) == 1, "signed creation dispatched once")
    print("PASS signed directory token and independent later write", flush=True)


async def histories(target, peer, key, source):
    # No attachment or question is executed. Use reference model fingerprints
    # on existing synthetic receipts, including features without a Rust writer.
    owner = SimpleNamespace(workspace_id=source["workspace_id"], user_id=source["user_id"])

    async def compare(model, body, equivalent, changed, request=None):
        action = "interaction" if request else "message"
        suffix = f"/interactions/{request}/responses" if request else "/messages"
        path = target.thread(0) + suffix
        digest = OperationJournal.fingerprint(
            SimpleNamespace(key=key),
            owner,
            target.id,
            source["thread_id"],
            action,
            model.model_validate(body),
            request,
        )
        target.db.execute(
            """INSERT INTO central_operations (
          target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at,
          account_scope,actor_device,origin_epoch,executor_id)
          SELECT target_id,workspace_id,user_id,?,thread_id,?,?,'confirmed',created_at,updated_at,
           account_scope,actor_device,origin_epoch,? FROM central_operations WHERE target_id=? AND operation_id=?""",
            (body["operationId"], action, digest, str(uuid4()), target.id, source["operation_id"]),
        )
        receipt = success(await peer.get(target.record(body)))
        check(receipt["state"] == "confirmed" and receipt["action"] == action, "synthetic receipt")
        check(
            success(await peer.post(path, json=dict(body, **equivalent))) == receipt, "same historical intent"
        )
        if request:
            upper = target.thread(0) + f"/interactions/{request.upper()}/responses"
            check(success(await peer.post(upper, json=body)) == receipt, "canonical interaction UUID")
            for invalid in (dict(body, dismiss=False, answers=None), dict(body, choice="decline")):
                refused(await peer.post(path, json=invalid), "WRITE_REJECTED", 422)
        for difference in changed:
            conflict(await peer.post(path, json=dict(body, **difference)))
        check(target.row(body)["fingerprint"] == digest, "untouched historical digest")

    stream = BytesIO()
    Image.new("RGB", (1, 1)).save(stream, format="PNG")
    image = "data:image/png;base64," + b64encode(stream.getvalue()).decode()
    file = {"name": "  合成.txt  ", "content": "  x\\y\n🌱  "}
    upload = target.body(text="  测试  ", expectedTurnId=None, files=[file], images=[image])
    await compare(
        MessageBody,
        upload,
        {"text": "测试", "files": [dict(file, name="合成.txt")]},
        [{"images": []}, {"files": []}, {"files": [dict(file, content=file["content"].strip())]}],
    )
    queued = target.body(text="fixture", expectedTurnId=None, inputVersion="a" * 64, followCurrent=True)
    await compare(
        MessageBody,
        queued,
        {"images": [], "files": []},
        [{"followCurrent": False}, {"inputVersion": "b" * 64}],
    )
    dismiss = target.body(contextVersion="a" * 64, dismiss=True)
    await compare(
        InteractionBody,
        dismiss,
        {"choice": None, "answers": None},
        [{"dismiss": False, "answers": {"value": ["First"]}}],
        str(uuid4()),
    )
    answer = target.body(contextVersion="b" * 64, answers={"z": ["测试"], "a": [" \u2028例\u2029 "]})
    await compare(
        InteractionBody,
        answer,
        {"dismiss": False, "answers": dict(reversed(answer["answers"].items()))},
        [{"answers": {"z": ["测试"]}}],
        str(uuid4()),
    )
    check(not target.host.calls("turn/start") and not target.host.calls("turn/steer"), "no historical writes")
    check(
        not any("result" in frame or "error" in frame for frame in target.host.frames), "no historical reply"
    )
    print("PASS Python receipt fingerprints for attachments, queueing, dismissals and answers", flush=True)


async def run(root, binary, dist, *, retire=False):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with GuardHost(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            key = (path.parent / "session-key").read_bytes()
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                async with login(url, cert.parent, password) as peer:
                    link = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
                    target = Target(actor, host, db, link)
                    # Resume and creation both take the Python scanner lock.
                    # Preload B's thread so its send tests RPC task isolation.
                    resume = target.body()
                    check(success(await target.resume(0, resume))["state"] == "confirmed", "preloaded")
                    if retire:
                        await histories(target, peer, key, target.row(resume))
                        await retired_grant(target, link["operationId"])
                    else:
                        # Start the short in-flight change on a fresh connection.
                        # Prior receipt probes can otherwise fill a monitor interval.
                        await revocations(target, peer, key)
                        await unavailable_guard(target)
                        await changes(target)
                        await signed(target, key)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "historical receipts and retired grant" if retire else "final guard",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        for retire in (True, False):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist, retire=retire))
    finish()
