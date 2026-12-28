"""P0-08 F03-046. Consume self-recovery proof once on isolated HTTPS, WSS and SSH."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import ssl
import tempfile

import httpx
from websockets.exceptions import InvalidStatus

from codex_rc.passwords import hash_password
from rust_cli import free_port
from rust_contract import async_response, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, TURN, eventually, login, success, workbench
from test_rust_account_budgets import RECOVER, snapshot
from test_rust_accounts import rotate
from test_rust_intent import IntentHost
from test_rust_lifecycle import error
from test_rust_roles import create, isolated, password, proofs
from test_rust_tickets import EMPTY, SETTINGS


class ResetHost(IntentHost):
    """Identify each original RPC by its authenticated role and actual reads."""

    def __init__(self, root):
        super().__init__(root)
        self.routes = {}

    async def handle(self, ws):
        # Observe notifications and responses too, not just request IDs sent
        # to Fixture.rpc. A read-only client must never answer an approval.
        class Wire:
            async def __aiter__(wire):
                async for raw in ws:
                    frame = json.loads(raw)
                    self.routes[wire].append((frame.get("method"), frame.get("params")))
                    yield raw

            async def send(wire, data):
                await ws.send(data)

        wire = Wire()
        self.routes[wire] = []
        await super().handle(wire)

    def verify(self, owners):
        check(len(self.auth) == owners and self.paths == [self.expected_path] * (2 * owners), "SSH paths")
        check(
            len(self.routes) == owners * 2 and not self.unexpected and not self.responses, "no extra channels"
        )
        primary = set()
        for wire, calls in self.routes.items():
            methods = [name for name, _ in calls]
            check(
                methods[:2] == ["initialize", "initialized"] and methods.count("initialize") == 1,
                "RPC handshake",
            )
            capabilities = calls[0][1]["capabilities"]
            if capabilities == {"experimentalApi": True, "requiredHumanApproval": True}:
                primary.add(wire)
                check("thread/items/list" not in methods and "thread/resume" in methods, "primary RPC")
            else:
                check(capabilities == {"experimentalApi": True}, "history without human approvals")
                check(set(methods[2:]) == {"account/read", "thread/items/list"}, "only verified item reads")
                check(methods[2] == "account/read", "verify history identity before reading")
                for name, params in calls[2:]:
                    if name == "account/read":
                        check(params == {"refreshToken": False}, "no account refresh")
                    else:
                        check(params["threadId"] == ACTIVE and params["turnId"] == TURN, "bound history")
        check(len(primary) == owners, "one primary and one history RPC per SSH")
        return primary

    async def connected(self, owners):
        async def ready():
            return (
                sum(any(name == "thread/items/list" for name, _ in calls) for calls in self.routes.values())
                >= owners
            )

        await eventually(ready)
        check(len(self.channels) == owners and self.clients == set(self.routes), "all original channels live")
        return self.verify(owners)


def guest(url, cert, source):
    # Separate fixture sources for the two independent five-attempt budgets.
    transport = httpx.AsyncHTTPTransport(
        verify=ssl.create_default_context(cafile=str(cert)), local_address=source, trust_env=False
    )
    return httpx.AsyncClient(
        transport=transport,
        base_url=url + "/api/v2/",
        headers={"Origin": url},
        timeout=25,
        event_hooks={"response": [async_response]},
    )


async def configure(client, username):
    question = dict(question="personal-phrase", answer=password())
    saved = success(await client.post(SETTINGS, json=dict(method="both", **question)))
    check(saved["method"] == "both" and saved["code"], "both credentials configured")
    return dict(username=username, password=password(), code=saved["code"], **question)


def denied(response, status=403):
    error(response, status)
    check(response.json()["code"] == f"HTTP_{status}", "recovery error code")
    if status == 403:
        check(response.json()["detail"] == "找回凭据不正确、已失效或未设置。", "generic denial")


def accepted(response):
    check(response.status_code == 200 and response.json() == {"accepted": True}, "reset accepted")
    check("x-rc-stub" not in response.headers and "set-cookie" not in response.headers, "no login")


def audits(db, user):
    return db.execute(
        """SELECT user_id,device_id,outcome FROM audit
           WHERE action='account.recovery.reset' AND object_id=?""",
        (user,),
    ).fetchall()


async def changed(db, user, current, visitor, body):
    # Keep BOTH snapshots valid for this proof. Re-salt the very same value,
    # so a request which first read the new row could succeed, never return 403.
    # BEGIN IMMEDIATE still permits the service to read the previous snapshot.
    for table, column, key, value in (
        ("users", "password_hash", "id", current),
        ("account_recovery", "answer_hash", "user_id", body["answer"]),
    ):
        fresh = hash_password(value)
        with db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute(f"UPDATE {table} SET {column}=? WHERE {key}=?", (fresh, user)).rowcount
            check(count == 1, "one synthetic row changed")
            expected = snapshot(db)
            request = asyncio.create_task(visitor.post(RECOVER, json=body))
            await asyncio.wait({request}, timeout=1.5)
        denied(await request)
        check(snapshot(db) == expected, "preserve newer credential material")

    # The service must return its own database timeout, not a client timeout.
    before = snapshot(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        denied(await visitor.post(RECOVER, json=body), 503)
    check(snapshot(db) == before, "no partial reset at writer timeout")
    print("PASS password and answer re-salting, writer timeout", flush=True)


async def ping(ws, sequence):
    async with asyncio.timeout(6):
        await ws.send(json.dumps({"type": "workbench.ping", "sequence": sequence}))
        while (message := json.loads(await ws.recv()))["type"] != "workbench.pong":
            pass
        check(message["sequence"] == sequence, "workbench active")


async def consume(db, user, member, peer, visitor, ws, body, own, other):
    before = snapshot(db)
    check(tuple(map(len, proofs(db, user))) == (1, 0, 2, 2), "proof and two live devices")
    # The audit insert follows password replacement, proof deletion and revocation.
    db.execute("""CREATE TRIGGER fail_reset AFTER INSERT ON audit
        WHEN NEW.action='account.recovery.reset' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    try:
        denied(await visitor.post(RECOVER, json=body), 503)
    finally:
        db.execute("DROP TRIGGER fail_reset")
    check(snapshot(db) == before, "complete account transaction rollback")
    await ping(ws, 2)
    await isolated(peer, own["targetId"], other["targetId"], own["connectionEpoch"])
    for client in member, peer:
        check(success(await client.get(SETTINGS))["method"] == "both", "devices still authorized")

    # Different replacements make the committed winner observable at next login.
    choices = [body, body | {"password": password()}]
    results = await asyncio.gather(*(visitor.post(RECOVER, json=item) for item in choices))
    statuses = [r.status_code for r in results]
    check(sorted(statuses) == [200, 403], ("concurrent consumption", statuses))
    winner = statuses.index(200)
    accepted(results[winner])
    denied(results[1 - winner])
    denied(await visitor.post(RECOVER, json=choices[winner]))
    check(not any(proofs(db, user)), "no proof, session or active device retained")
    check(audits(db, user) == [(None, None, "success")], "one anonymous reset audit")
    return choices[winner]["password"], choices[1 - winner]["password"]


async def exercise(db, user, current, member, peer, admin, visitor, url, tls, host):
    other = success(await admin.post(ENROLL, json=host.enrollment(remember=False)))
    # Establish both RPCs before the second owner has any SSH transport.
    # This also exercises servers that discover threads only for a live page.
    async with workbench(admin, url, tls, admin.headers["X-RC-Device"]) as page:
        await ping(page, 1)
        primary = await host.connected(1)
        survivor = host.channels.copy()
        original = host.clients.copy()
    own = success(await member.post(ENROLL, json=host.enrollment(remember=False)))
    check(survivor and survivor < host.channels, "two independent transports to one SSH account")
    body = await configure(member, "worker")
    device = member.headers["X-RC-Device"]
    async with workbench(member, url, tls, device) as ws:
        await ping(ws, 1)
        check(primary < await host.connected(2) and original < host.clients, "independent RPC pairs")
        chosen, lost = await consume(db, user, member, peer, visitor, ws, body, own, other)
        await asyncio.wait_for(ws.wait_closed(), 8)
        check(ws.close_code == 1008, ("revoked workbench close", ws.close_code))
    for old in member, peer:
        error(await old.get(SETTINGS), 401)
        check(not success(await old.get("auth/session"))["authenticated"], "browser no longer signed in")
    try:
        async with workbench(member, url, tls, device):
            raise AssertionError("old device reconnected")
    except InvalidStatus as exc:
        check(exc.response.status_code == 403, ("WSS denial", exc.response.status_code))
        print("PASS revoked workbench closed", ws.close_code, "and re-entry denied", 403, flush=True)

    async def survivor_only():
        return host.channels == survivor and host.clients == original

    await eventually(survivor_only)
    await isolated(admin, other["targetId"], own["targetId"], other["connectionEpoch"])
    version = success(await visitor.get("auth/session"))["loginVersion"]
    for invalid in current, lost:
        error(
            await visitor.post(
                "auth/login",
                headers={"X-RC-Login": version},
                json={"username": "worker", "password": invalid},
            ),
            401,
        )
    async with login(url, tls, chosen, "worker") as fresh:
        check(success(await fresh.get(SETTINGS)) == EMPTY, "must reconfigure recovery")
        await isolated(fresh, own["targetId"], other["targetId"])
        check(host.channels == survivor, "a reset never restores a non-remembered target")
        replacement = await configure(fresh, "worker")
        check(replacement["code"] != body["code"], "new proof")
        denied(await visitor.post(RECOVER, json=body))
        check(success(await fresh.get(SETTINGS))["method"] == "both", "replacement retained")
    check(await survivor_only() and host.verify(2) & host.clients == primary, "original owner RPCs only")
    check(audits(db, user) == [(None, None, "success")], "no replay")
    print("PASS audit rollback, simultaneous reset, browser, WSS and SSH invalidation", flush=True)


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with ResetHost(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            async with (
                login(url, cert.parent, initial) as admin,
                guest(url, cert, "127.0.0.2") as first,
                guest(url, cert, "127.0.0.1") as second,
            ):
                current = password()
                owner = (await rotate(admin, initial, current))["user"]["id"]
                body = await configure(admin, "admin")
                await changed(db, owner, current, first, body)
                user, chosen = await create(admin, url, cert.parent, "worker")
                async with (
                    login(url, cert.parent, chosen, "worker") as member,
                    login(url, cert.parent, chosen, "worker") as peer,
                ):
                    await exercise(db, user, chosen, member, peer, admin, second, url, cert.parent, host)
                check(not audits(db, owner), "no delayed write after timeout")
                accepted(await first.post(RECOVER, json=body))
                denied(await first.post(RECOVER, json=body))
                check(audits(db, owner) == [(None, None, "success")], "retry committed once")
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "self-recovery transaction", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
