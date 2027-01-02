"""P0-02D. Workspace isolation and stale authorization on disposable HTTPS services."""

import argparse
import asyncio
from contextlib import closing, contextmanager
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SAVED, Fixture, login, success, workbench
from test_rust_accounts import USERS, rotate


class CatalogGate(Fixture):
    def __init__(self, root):
        super().__init__(root)
        self.pending = None
        self.running = False
        self.loaded.clear()
        self.saved = {SAVED}
        self.arrived = asyncio.Event()
        self.released = asyncio.Event()
        self.released.set()

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("includedThreadIds") == [SAVED]:
            if not self.released.is_set():
                self.arrived.set()
                await self.released.wait()
        return await super().rpc(ws, method, params)


def denied(response, status):
    check(response.status_code == status, (response.request.url.path, response.status_code, status))
    check("x-rc-stub" not in response.headers, "placeholder")
    check("items" not in response.json(), "private data")


def members(workspace):
    return f"workspaces/{workspace}/members"


async def workspaces(actor, own, other):
    view = own["workspace"]
    user = own["user"]
    check(view["id"] != other["workspace"]["id"], "workspace isolation")
    expected = {"userId": user["id"], "username": user["username"], "role": "owner"}
    for path, item in (("workspaces", view), (members(view["id"]), expected)):
        reply = await actor.get(path)
        check("x-rc-stub" not in reply.headers and success(reply) == {"items": [item]}, "owner projection")
        denied(await actor.get(path, headers={"X-RC-Device": other["deviceId"]}), 401)
    for workspace in (other["workspace"]["id"], str(uuid4())):
        reply = await actor.get(members(workspace))
        denied(reply, 404)
        check(reply.json()["detail"] == "工作区不可用。", "workspace enumeration")


def age(db, device):
    db.execute("UPDATE web_sessions SET issued_at=unixepoch()-3600 WHERE device_id=?", (device,))


def issued(db, device):
    return db.execute("SELECT issued_at FROM web_sessions WHERE device_id=?", (device,)).fetchone()[0]


@contextmanager
def revoke_after_identity(db, actor, change):
    # Both services update last_seen after reading their identity snapshot. Mutate only
    # the private fixture database at that exact point, before the business write begins.
    device = actor.headers["X-RC-Device"]
    db.execute("UPDATE devices SET last_seen=0 WHERE id=?", (device,))
    db.execute(f"""CREATE TRIGGER change_authority AFTER UPDATE OF last_seen ON devices
               WHEN OLD.last_seen=0 AND NEW.last_seen>0 BEGIN {change}; END""")
    try:
        yield
    finally:
        db.execute("DROP TRIGGER change_authority")
    check(
        db.execute("SELECT last_seen FROM devices WHERE id=?", (device,)).fetchone()[0] > 0,
        "gate not entered",
    )


async def stale_admin(db, actor, change):
    before = db.execute("SELECT COUNT(*) FROM audit WHERE action='user.create'").fetchone()
    with revoke_after_identity(db, actor, change):
        response = await actor.post(
            USERS, json={"username": "stale-grant", "password": secrets.token_urlsafe(24)}
        )
    denied(response, 403)
    check(not db.execute("SELECT 1 FROM users WHERE username='stale-grant'").fetchone(), "unexpected write")
    check(
        db.execute("SELECT COUNT(*) FROM audit WHERE action='user.create'").fetchone() == before,
        "unexpected audit",
    )


def appearance(revision, theme):
    return {
        "revision": revision,
        "settings": {
            "theme": theme,
            "chatWidth": 90,
            "statusFields": ["quota"],
            "renderAllMessages": False,
            "autoInteractionPopup": False,
            "terminalPasteEnter": False,
            "confirmSystemPaste": True,
        },
    }


async def personal(db, actor):
    before = success(await actor.get("appearance"))
    body = appearance(before["revision"], "dark")
    with revoke_after_identity(
        db, actor, "UPDATE web_sessions SET issued_at=issued_at-1 WHERE device_id=NEW.id"
    ):
        denied(await actor.put("appearance", json=body), 403)
    check(success(await actor.get("appearance")) == before, "appearance rollback")
    saved = success(await actor.put("appearance", json=body))
    check(saved["revision"] == before["revision"] + 1, "new snapshot can still write")


async def accounts(actor, view, url, tls, db, admin_password):
    name = "fixture-worker"
    temporary, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    body = {"username": name, "password": temporary}
    worker = success(await actor.post(USERS, json=body))
    db.execute("UPDATE workspaces SET label='Fixture workspace' WHERE owner_id=?", (worker["id"],))
    async with login(url, tls, temporary, name) as member:
        denied(await member.get("workspaces"), 403)
        denied(await member.get(members(view["workspace"]["id"])), 403)
        private = await rotate(member, temporary, password)
        check(private["workspace"]["label"] == "Fixture workspace", "persisted label")
        await workspaces(actor, view, private)
        await workspaces(member, private, view)
        await personal(db, member)
        success(await actor.patch(f"{USERS}/{worker['id']}/role", json={"platformRole": "admin"}))
        denied(await member.get("workspaces"), 401)
    async with login(url, tls, password, name) as elevated:
        success(await elevated.get(USERS))
        device = elevated.headers["X-RC-Device"]
        old = issued(db, device)
        await stale_admin(
            db, elevated, "UPDATE web_sessions SET issued_at=issued_at-3600 WHERE device_id=NEW.id"
        )
        check(issued(db, device) == old - 3600, "changed issuance")
        check(not success(await elevated.get("auth/session"))["needsConfirmation"], "older login")
        success(await elevated.get(USERS))
        await stale_admin(db, elevated, "UPDATE users SET platform_role='user' WHERE id=NEW.user_id")
        denied(await elevated.get(USERS), 403)
        success(await elevated.get("workspaces"))
        saved = success(await elevated.get("appearance"))
        with revoke_after_identity(db, elevated, "DELETE FROM memberships WHERE user_id=NEW.user_id"):
            denied(await elevated.put("appearance", json=appearance(saved["revision"], "light")), 403)
        denied(await elevated.get("workspaces"), 401)
        denied(await elevated.get(members(private["workspace"]["id"])), 401)
    async with login(url, tls, admin_password) as peer:
        await stale_admin(db, peer, "UPDATE devices SET revoked_at=unixepoch() WHERE id=NEW.id")
        denied(await peer.get("workspaces"), 401)
        success(await actor.get(USERS))


async def inflight(host, actor, password, db):
    device = actor.headers["X-RC-Device"]
    age(db, device)
    old = issued(db, device)
    check(not success(await actor.get("auth/session"))["needsConfirmation"], "valid old session")
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    base = f"targets/{target['targetId']}/threads/{SAVED}"
    epoch = target["connectionEpoch"]
    resume = success(
        await actor.post(base + "/resume", json={"operationId": str(uuid4()), "connectionEpoch": epoch})
    )
    check(resume["state"] == "confirmed", "fixture resume")
    host.released.clear()
    operation = str(uuid4())
    body = {"operationId": operation, "connectionEpoch": epoch, "text": "fixture", "expectedTurnId": None}
    action = asyncio.create_task(actor.post(base + "/messages", json=body))
    try:
        async with asyncio.timeout(8):
            await host.arrived.wait()
        check(not action.done(), "request reached catalog gate")
        success(await actor.post("auth/confirm", json={"password": password}))
        check(issued(db, device) > old, "confirmation refreshed timestamp")
    finally:
        host.released.set()
        response = await action
    denied(response, 403)
    check(not any(frame.get("method", "").startswith("turn/") for frame in host.frames), "native dispatch")
    success(await actor.get(base + "/control"))
    result = db.execute("SELECT state FROM central_operations WHERE operation_id=?", (operation,)).fetchall()
    check(result in ([], [("rejected",)]), "stale write receipt")
    fresh = success(await actor.post(base + "/messages", json=body | {"operationId": str(uuid4())}))
    check(fresh["state"] == "confirmed" and len(host.calls("turn/start")) == 1, "new authorization")
    success(await actor.post(f"targets/{target['targetId']}/disconnect", json={"connectionEpoch": epoch}))


async def confirmed_stream(actor, url, root, password):
    device = actor.headers["X-RC-Device"]
    async with asyncio.timeout(12), workbench(actor, url, root, device) as ws:
        for number in (1, 2):
            if number == 2:
                success(await actor.post("auth/confirm", json={"password": password}))
            await ws.send(json.dumps({"type": "workbench.ping", "sequence": number}))
            while (frame := json.loads(await ws.recv()))["type"] != "workbench.pong":
                pass
            check(frame["sequence"] == number, "stale heartbeat")
        success(await actor.post("auth/logout", json={}))
        await ws.send(json.dumps({"type": "workbench.ping", "sequence": 3}))
        await ws.wait_closed()


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with CatalogGate(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (temporary, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, temporary) as actor:
                password = secrets.token_urlsafe(24)
                view = await rotate(actor, temporary, password)
                await accounts(actor, view, url, cert.parent, db, password)
                await inflight(host, actor, password, db)
                await confirmed_stream(actor, url, cert.parent, password)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "workspaces, owner, stale authorization", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
