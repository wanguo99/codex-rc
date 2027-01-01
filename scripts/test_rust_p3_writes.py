"""P3-01. HTTP writes, exact previews and atomic batches on two disposable backends."""

import argparse
import asyncio
from base64 import b64decode, b64encode
from contextlib import ExitStack, closing, contextmanager
from io import BytesIO
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from PIL import Image

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, PIN_SETTING, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_intent import conflict, hidden
from test_rust_limits import error
from test_rust_serial_messages import Wire


def picture(kind):
    buffer = BytesIO()
    Image.new("RGB", (32, 16), "orange").save(buffer, format=kind)
    return f"data:image/{kind};base64," + b64encode(buffer.getvalue()).decode()


def jpeg(value):
    prefix = "data:image/jpeg;base64,"
    check(value.startswith(prefix), "only sanitized JPEGs")
    with Image.open(BytesIO(b64decode(value[len(prefix) :], validate=True)), formats=("JPEG",)) as image:
        image.load()
        check(image.size == (32, 16), "dimensions preserved")


class Project(Wire):
    def __init__(self, root):
        super().__init__(root)
        self.pictures = [picture(kind) for kind in ("png", "jpeg", "webp")]
        self.tiff = picture("tiff").split(",", 1)[1]
        self.archive = set()

    def meta(self, thread):
        row = super().meta(thread)
        row.update(
            model="text-only" if thread == self.threads[1] else "fixture", modelProvider="fixture-provider"
        )
        if thread in self.threads:
            index = self.threads.index(thread)
            row["cwd"] = ("/z", "/a", "relative", "/a", "/", "/开发")[index % 6]
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            check(params.get("currentAccountOnly") is True, "account only")
            if params.get("ancestorThreadId") or params.get("attachedToThreadId"):
                return {"data": []}
            source = self.archive if params["archived"] else self.saved
            rows = [self.meta(i) for i in params.get("includedThreadIds", self.threads) if i in source]
            if params.get("cwd"):
                rows = [r for r in rows if r["cwd"] == params["cwd"]]
            return {"data": rows[: params["limit"]]}
        if method == "thread/archive":
            ident = params["threadId"]
            self.saved.remove(ident)
            self.archive.add(ident)
            return {}
        if method == "thread/unarchive":
            ident = params["threadId"]
            self.archive.remove(ident)
            self.saved.add(ident)
            return {}
        if method == "turn/interrupt":
            return {}
        if method == "model/list":
            check(params["modelProvider"] == "fixture-provider", "model scope")
            if not params.get("cursor"):
                return {"data": [], "nextCursor": "models-next"}
            return {
                "data": [
                    dict(model="fixture", inputModalities=["text", "image"]),
                    dict(model="text-only", inputModalities=["text"]),
                ]
            }
        if method == "thread/items/read":
            urls = self.pictures + ["https://invalid.invalid", "data:image/jpeg;base64," + self.tiff]
            content = [dict(type="text", text="literal [image]"), dict(type="localImage", path="hidden")]
            content += [dict(type="image", url=value) for value in urls]
            return {"data": [dict(turnId="t", item=dict(type="userMessage", id="i", content=content))]}
        return await super().rpc(ws, method, params)


async def messages(t, peer):
    paths = success(await t.client.get(t.base + "/directories"))
    check(paths["paths"] == ["/", "/a", "/z", "/开发"], "sorted account directories")
    for bad in ("/", "relative", "/unknown", "/a/../z", "C:\\other"):
        check(success(await t.create(t.body(cwd=bad)))["state"] == "rejected", "path denied")
    check(not t.host.calls("fs/getMetadata") and not t.host.calls("thread/start"), "no arbitrary probe")
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "attach")
    path = t.thread(0)
    detail = path + "/items/i"
    preview = success(await t.client.get(detail, params=dict(turnId="t", images="true")))
    check(preview["text"] == "" and preview["images"][3:] == [None, None], "image slots")
    for value in preview["images"][:3]:
        jpeg(value)
    check(len(preview["images"]) == 5, "local images excluded")
    hidden(await t.client.get(detail, params=dict(turnId="t", images=True, offset=1)))
    for mime in ("png", "jpeg", "webp"):
        bad = t.body(text="", expectedTurnId=None, images=[f"data:image/{mime};base64," + t.host.tiff])
        check(success(await t.message(0, bad))["state"] == "rejected", "disguised TIFF")
    check(not t.host.writes(0), "no unsupported dispatch")
    # Only a fresh operation may resend a rejected message. Keep the original
    # attempt immutable, including when another device reads the receipt.
    check(success(await peer.get(t.record(bad)))["state"] == "rejected", "failed receipt lost")
    files = [dict(name=" 名 ", content="第一行\n😀")]
    body = t.body(text="  😀e\u0301  ", expectedTurnId=None, files=files, images=t.host.pictures)
    reply = success(await t.message(0, body))
    check(reply["state"] == "confirmed", "mixed input")
    check(success(await peer.post(path + "/messages", json=body)) == reply, "peer retry")
    conflict(await t.message(0, dict(body, text="changed")))
    [(method, wire)] = t.host.writes(0)
    check(method == "turn/start" and wire["clientUserMessageId"] == body["operationId"], "one turn")
    check(
        wire["input"][:2]
        == [dict(type="text", text="😀e\u0301"), dict(type="text", text="文件附件 名\n第一行\n😀")],
        "text then file",
    )
    check(len(wire["input"]) == 5, "all parts")
    for value in wire["input"][2:]:
        jpeg(value["url"])
    interrupt = path + "/interrupt"
    stale = t.body(expectedTurnId="other")
    check(success(await peer.post(interrupt, json=stale))["state"] == "rejected", "wrong turn")
    turn = t.host.current[t.host.threads[0]]
    intent = t.body(expectedTurnId=turn)
    receipt = success(await peer.post(interrupt, json=intent))
    check(receipt["state"] == "confirmed", "interrupt")
    check(success(await t.client.post(interrupt, json=intent)) == receipt, "interrupt retry")
    check(t.host.calls("turn/interrupt") == [dict(threadId=t.host.threads[0], turnId=turn)], "only once")


async def model_race(t):
    check(success(await t.resume(5, t.body()))["state"] == "confirmed", "image race attachment")
    ident = t.host.threads[5]
    data = t.body(text="model guard", expectedTurnId=None, images=t.host.pictures[:1])
    async with t.host.hold("model/list", [t.message(5, data)]) as tasks:
        t.host.pause = None
        await t.host.emit("thread/settings/updated", threadId=ident, threadSettings={"model": "text-only"})
    check(success(tasks[0].result())["state"] == "rejected", "image sent after model changed")
    check(not t.host.writes(5), "image reached unsupported provider")


@contextmanager
def damaged_row(db, table, key, value, changes):
    # Commit one damaged fixture row so the server's independent reader sees it.
    row = db.execute(f"SELECT * FROM {table} WHERE {key}=?", (value,)).fetchone()
    check(row is not None, ("missing fixture", table))
    statement = f"UPDATE {table} SET {changes}" if changes else f"DELETE FROM {table}"
    with db:
        if changes == "state='invalid'":
            # Only this disposable fixture connection can create an invalid state.
            db.execute("PRAGMA ignore_check_constraints=ON")
        try:
            check(db.execute(f"{statement} WHERE {key}=?", (value,)).rowcount == 1, table)
        finally:
            db.execute("PRAGMA ignore_check_constraints=OFF")
    try:
        yield
    finally:
        with db:
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES ({','.join('?' for _ in row)})", row)


async def damaged_batches(t, peer, body, url, original):
    batch = ("central_batches", "batch_id", body["batchId"])
    op = body["items"][1]["operationId"]
    member = ("central_batch_members", "operation_id", op)
    receipt = ("central_operations", "operation_id", op)
    check(t.client.headers["X-RC-Device"] != peer.headers["X-RC-Device"], "independent batch reader")
    actors = [batch, *(("central_operations", "operation_id", i["operationId"]) for i in body["items"])]
    for changes in (
        # Equality alone cannot prove an actor when every row is blank.
        *(
            [(row, f"actor_device={blank}") for row in actors]
            for blank in ("'  '", "char(9)", "char(28,29,30,31)")
        ),
        # The other authorized device can read the receipt, but the standalone
        # unarchive it performed cannot supply this batch's original actor.
        [(receipt, "actor_device=(SELECT actor_device FROM central_operations WHERE action='unarchive')")],
        [(receipt, "actor_device=NULL")],
        [(receipt, "actor_device=X'FF'")],
        [(batch, "actor_device=X'FF'")],
        [(receipt, "state='awaiting_confirmation'")],
        [(receipt, "state='awaiting_confirmation',updated_at=1")],
        [(batch, "account_scope=X'FF'")],
        [(batch, "fingerprint=X'FF'")],
        [(batch, "item_count=1.5")],
        [(batch, "executor_id=X'FF'"), (member, "decision='pending'")],
        [(batch, "origin_epoch=CAST(X'FF' AS TEXT)"), (member, "decision='pending'")],
        [(member, None)],
        [(member, "thread_id=X'FF'")],
        [(member, "position=1.5")],
        [(member, "decision='skipped'")],
        [(member, "decision='skipped'"), (receipt, "origin_epoch='elsewhere'")],
        [(receipt, None)],
        [(receipt, "state='invalid'")],
        [(receipt, "state='submitting',executor_id=X'FF'")],
        [(receipt, "state='submitting',origin_epoch=X'FF'")],
        [(receipt, "state='submitting',updated_at=X'FF'")],
        [(receipt, "reviewed_at=X'FF'")],
    ):
        with ExitStack() as stack:
            for selector, change in changes:
                stack.enter_context(damaged_row(t.db, *selector, change))
            response = await peer.get(url)
            hidden(response)
            check("items" not in response.json(), "no partial batch")
            retry = await t.client.post(t.base + "/batch", json=body)
            hidden(retry)
            check(retry.json().get("phase") == "unverified", "no permission to start over")
            if any(change and "submitting" in change for _, change in changes):
                state = t.db.execute("SELECT state FROM central_operations WHERE operation_id=?", (op,))
                check(state.fetchone() == ("submitting",), "unverified receipt not settled")
            if any(change and "awaiting_confirmation" in change for _, change in changes):
                state = t.db.execute("SELECT state FROM central_operations WHERE operation_id=?", (op,))
                check(state.fetchone() == ("awaiting_confirmation",), "invalid batch state not settled")
            if (member, "decision='pending'") in changes:
                decision = t.db.execute(
                    "SELECT decision FROM central_batch_members WHERE operation_id=?", (op,)
                ).fetchone()
                check(decision == ("pending",), "no inferred settlement on damaged ownership evidence")
        check(success(await peer.get(url)) == original, "restored batch")
    # A third member pointing at the standalone unarchive must not disappear
    # from the member count just because the operation binding differs.
    extra = t.db.execute("SELECT operation_id FROM central_operations WHERE action='unarchive'").fetchone()[0]
    with t.db:
        t.db.execute(
            """INSERT INTO central_batch_members SELECT target_id,batch_id,2,'extra',?,
               fingerprint,'skipped',updated_at FROM central_batch_members WHERE operation_id=?""",
            (extra, op),
        )
    try:
        hidden(await peer.get(url))
        hidden(await t.client.post(t.base + "/batch", json=body))
    finally:
        with t.db:
            t.db.execute("DELETE FROM central_batch_members WHERE operation_id=?", (extra,))
    check(success(await peer.get(url)) == original, "extra member removed")
    check(
        t.host.calls("thread/archive") == [dict(threadId=i["threadId"]) for i in body["items"]],
        "no replay while damaged or after restoration",
    )


async def batches(t, peer, rust):
    path = t.base + "/batch"
    for route in ("interrupt", "archive", "unarchive"):
        response = await peer.post(t.thread(1) + "/" + route, json={})
        check(response.status_code == 422, ("missing management intent", route))
    check((await peer.request("DELETE", t.thread(1), json={})).status_code == 422, "missing confirmation")
    check((await peer.post(path, json={})).status_code == 422, "missing manifest")
    items = [dict(threadId=i, operationId=str(uuid4())) for i in t.host.threads[1:3]]
    body = dict(connectionEpoch=t.epoch, batchId=str(uuid4()), action="archive", confirmed=True, items=items)
    url = t.base + "/batches/" + body["batchId"]
    for invalid in (
        dict(confirmed=1),
        dict(confirmed=False),
        dict(items=items * 2),
        dict(batchId=items[0]["operationId"]),
    ):
        response = await t.client.post(path, json=body | invalid)
        check(response.status_code == 422, "explicit batch and unique IDs")
    hidden(await peer.get(url))
    with t.db:
        t.db.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON central_batch_members WHEN NEW.position=1
        BEGIN SELECT RAISE(ABORT,'synthetic second member failure'); END""")
    result = await t.client.post(path, json=body)
    check(result.is_error and not t.host.calls("thread/archive"), "no dispatch on storage failure")
    for table in ("central_batches", "central_batch_members"):
        check(t.db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] == 0, "atomic manifest rollback")
    with t.db:
        t.db.execute("DROP TRIGGER fail_second")
    async with t.host.hold("thread/archive", [t.client.post(path, json=body)]) as tasks:
        t.host.pause = None
        pending = success(await peer.post(path, json=body))
        check([i["state"] for i in pending["items"]] == ["submitting", "pending"], "whole manifest")
        check(success(await peer.get(url)) == pending, "concurrent read")
        conflict(await peer.post(path, json=dict(body, items=items[::-1])))
        conflict(
            await peer.post(
                t.thread(2) + "/archive",
                json=dict(operationId=items[1]["operationId"], connectionEpoch=t.epoch),
            )
        )
    result = success(tasks[0].result())
    check([i["state"] for i in result["items"]] == ["confirmed", "confirmed"], "archive results")
    check(
        success(await peer.get(url)) == result and success(await peer.post(path, json=body)) == result,
        "batch retry",
    )
    check(
        t.host.calls("thread/archive") == [dict(threadId=i["threadId"]) for i in items],
        "ordered one-shot dispatch",
    )
    restore = t.thread(1) + "/unarchive"
    standalone = t.body()
    receipt = success(await peer.post(restore, json=standalone))
    check(
        receipt["state"] == "confirmed" and receipt == success(await t.client.post(restore, json=standalone)),
        "unarchive once",
    )
    check(t.host.calls("thread/unarchive") == [dict(threadId=t.host.threads[1])], "restore exactly once")
    if rust:
        await damaged_batches(t, peer, body, url, result)
    with t.db:
        t.db.execute("UPDATE central_batch_members SET fingerprint='damaged' WHERE position=1")
    hidden(await peer.get(url))


async def boundaries(t):
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "attach for deployed budgets")
    files = [dict(name="名", content="第一行\n😀")]
    images = t.host.pictures
    text = "😀e\u0301"
    valid = dict(text=text, expectedTurnId=None, files=files, images=images)
    data = b64decode(images[1].split(",")[1])
    larger = "data:image/jpeg;base64," + b64encode(data + b"x").decode()
    for invalid in (
        dict(text=text + "x"),
        dict(files=[dict(files[0], name="名x")]),
        dict(images=images + images[:1]),
        dict(images=[larger]),
    ):
        error(
            await t.message(0, t.body(**(valid | invalid))),
            422,
            "HTTP_422",
            "deployment limit",
            "unverified",
            "reconcile",
        )
    check(not t.host.writes(0), "over-limit input reached daemon")
    # A provider can cache its model list across requests. Test two distinct
    # native models in that same catalog without mutating the cache.
    check(success(await t.resume(1, t.body()))["state"] == "confirmed", "second model")
    check(success(await t.message(1, t.body(**valid)))["state"] == "rejected", "text-only model")
    check(not t.host.writes(1), "unsupported model got an image")
    check(success(await t.message(0, t.body(**valid)))["state"] == "confirmed", "all limits exact")
    [(method, wire)] = t.host.writes(0)
    check(method == "turn/start" and len(wire["input"]) == 5, "exactly one complete turn")
    for value in wire["input"][2:]:
        jpeg(value["url"])


async def run(root, binary, dist, reduced=False):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Project(root).listen() as host:
        limits = {}
        if reduced:
            cap = max(len(b64decode(value.split(",")[1])) for value in host.pictures)
            limits = dict(
                message_chars=3, image_count=3, image_source_bytes=cap, file_count=1, text_file_bytes=17
            )
            if binary:
                profile = root / "test.toml"
                profile.write_text(
                    f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
                    + "".join(f"max_{name}={value}\n" for name, value in limits.items())
                )
                profile.chmod(0o600)
        server = (
            start_rust(root, port, binary)
            if binary
            else start_python(root, port, dist, message_limits=limits)
        )
        with server as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as client:
                secret = secrets.token_urlsafe(24)
                await rotate(client, initial, secret)
                async with login(url, cert.parent, secret) as peer:
                    link = success(await client.post(ENROLL, json=host.enrollment(False)))
                    target = Target(client, host, db, link)
                    if reduced:
                        await boundaries(target)
                    else:
                        await model_race(target)
                        await messages(target, peer)
                        await batches(target, peer, rust=bool(binary))
                    check(not host.unexpected, host.unexpected)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "deployed exact limits"
        if reduced
        else "directories, image slots, mixed input, interrupt and atomic batch",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        for reduced in (False, True):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), reduced))
    finish()
