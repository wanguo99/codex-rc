"""P0-03B. Role changes and stock invitation and recovery flows on disposable HTTPS services."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import json
from pathlib import Path
import secrets
import sqlite3
import ssl
import tempfile

import httpx

from rust_cli import free_port
from rust_contract import async_response, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, Fixture, login, success
from test_rust_accounts import OPEN, TICKETS, USERS, rotate
from test_rust_lifecycle import error, wait_disconnected
from test_rust_tickets import EMPTY, SETTINGS, USE, body, issue


def password():
    return secrets.token_urlsafe(24)


async def create(actor, url, tls, name):
    temporary, chosen = password(), password()
    user = success(await actor.post(USERS, json={"username": name, "password": temporary}))
    async with login(url, tls, temporary, name) as member:
        await rotate(member, temporary, chosen)
        success(await member.post("auth/logout"))
    return user["id"], chosen


async def isolated(client, own, foreign, epoch=None):
    items = success(await client.get("targets"))["items"]
    check([(row["id"], row["role"]) for row in items] == [(own, "owner")], "owner grants")
    check((await client.get(f"targets/{foreign}/status")).status_code == 404, "foreign target")
    if epoch:
        actual = success(await client.get(f"targets/{own}/status"))
        check(actual["connectionEpoch"] == epoch and actual["state"] == "online", "original connection")


async def online(client, host, target):
    status = success(
        await client.post(f"targets/{target}/connect", json=host.enrollment(remember=False)["credential"])
    )
    async with asyncio.timeout(8):
        while status["state"] == "connecting":
            await asyncio.sleep(0.05)
            status = success(await client.get(f"targets/{target}/status"))
    check(status["state"] == "online" and host.channels, "original owner reconnected")
    return status


def proofs(db, user):
    return (
        db.execute("SELECT code_digest FROM account_recovery WHERE user_id=?", (user,)).fetchall(),
        db.execute(
            "SELECT id FROM account_tickets WHERE issuer=? OR subject=? ORDER BY id", (user, user)
        ).fetchall(),
        db.execute(
            "SELECT device_id FROM web_sessions WHERE user_id=? ORDER BY device_id", (user,)
        ).fetchall(),
        db.execute(
            "SELECT id FROM devices WHERE revoked_at IS NULL AND user_id=? ORDER BY id", (user,)
        ).fetchall(),
    )


async def configure(member):
    saved = success(await member.post(SETTINGS, json={"method": "code"}))
    check(saved["method"] == "code" and saved["code"], "recovery setup")


async def roles(actor, guest, db, url, tls, hosts):
    admin, host = hosts
    name = "role-worker"
    user, chosen = await create(actor, url, tls, name)
    role = f"{USERS}/{user}/role"
    owner = success(await actor.post(ENROLL, json=admin.enrollment(remember=False)))
    foreign = owner["targetId"]
    keep = await issue(actor, "unrelated")
    target = None
    for previous, desired in (("user", "admin"), ("admin", "user")):
        async with login(url, tls, chosen, name) as first, login(url, tls, chosen, name) as second:
            check(success(await first.get(SETTINGS)) == EMPTY, "prior recovery removed")
            membership = success(await first.get("auth/session"))
            check(membership["user"]["platformRole"] == previous, "initial role")
            if target is None:
                link = success(await first.post(ENROLL, json=host.enrollment(remember=False)))
                target = link["targetId"]
                workspace = membership["workspace"]
                stale = [body(await issue(actor, name, "recovery"), password())]
            else:
                check(membership["workspace"] == workspace, "same workspace")
                await isolated(first, target, foreign)
                link = await online(first, host, target)
                stale = [
                    body(await issue(first, "old-issuer"), password()),
                    body(success(await first.post(OPEN, json={})), password(), "old-open"),
                ]
            await configure(first)
            before = proofs(db, user)
            check(tuple(map(len, before)) == (1, len(stale), 2, 2), "real recovery, tickets and devices")
            success(await actor.patch(role, json={"platformRole": previous}))
            check(proofs(db, user) == before, "same role retained proofs")
            for client in (first, second):
                await isolated(client, target, foreign, link["connectionEpoch"])
            check(host.channels, "same role retained SSH")
            updated = success(await actor.patch(role, json={"platformRole": desired}))
            check(updated["platformRole"] == desired, "role changed")
            await wait_disconnected(host)
            check(proofs(db, user) == ([], [], [], []), "stale authority removed")
            for client in (first, second):
                error(await client.get("targets"), 401)
            for payload in stale:
                error(await guest.post(USE, json=payload), 403)
            await isolated(actor, foreign, target, owner["connectionEpoch"])
            check(
                admin.channels
                and [t["id"] for t in success(await actor.get(TICKETS))["items"]] == [keep["id"]],
                "other owner unaffected",
            )
    async with login(url, tls, chosen, name) as member:
        view = success(await member.get("auth/session"))
        check(view["workspace"] == workspace and view["user"]["platformRole"] == "user", "original account")
        check(success(await member.get(SETTINGS)) == EMPTY, "no obsolete recovery")
        link = await online(member, host, target)
        await isolated(member, target, foreign, link["connectionEpoch"])
    changes = db.execute(
        "SELECT action FROM audit WHERE object_id=? AND action LIKE 'platform.%' ORDER BY id", (user,)
    ).fetchall()
    check(changes == [("platform.promote",), ("platform.demote",)], "no audit for unchanged role")


async def chromium(**payload):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_roles_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stages, _ = await asyncio.wait_for(proc.communicate(json.dumps(payload).encode()), timeout=90)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    check(proc.returncode == 0, "browser " + stages.decode().strip())
    check(stages.strip() in (b"recovery choice", b"direct administrator code"), "browser entry")
    print("PASS Chromium open, directed and", stages.decode().strip(), flush=True)


async def capacity(db, guest, directed):
    # Synthetic, disabled accounts on this private service only. Restore capacity
    # before exercising the exact same directed ticket through the stock page.
    with db:
        size = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        db.executemany(
            """INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
                          VALUES(?,?,'!fixture','user',0,unixepoch())""",
            [(f"filler-{i}", f"filler-{i}") for i in range(1000 - size)],
        )
    error(await guest.post(USE, json=body(directed, password())), 409)
    check(db.execute("SELECT COUNT(*) FROM users").fetchone() == (1000,), "capacity")
    with db:
        db.execute("DELETE FROM users WHERE id LIKE 'filler-%'")


async def redemption(actor, guest, db, url, tls, hosts):
    member = "recovery-member"
    user, previous = await create(actor, url, tls, member)
    host = hosts[0]
    async with login(url, tls, previous, member) as active:
        await configure(active)
        target = success(await active.post(ENROLL, json=host.enrollment(remember=False)))["targetId"]
        tickets = {
            "directed": await issue(actor, "direct-member"),
            "open": success(await actor.post(OPEN, json={})),
            "recovery": await issue(actor, member, "recovery"),
        }
        await capacity(db, guest, tickets["directed"])
        check(host.channels and len(proofs(db, user)[0]) == 1, "online before recovery")
        await chromium(
            url=url, tickets=tickets, passwords={key: password() for key in tickets}, target=target
        )
        await wait_disconnected(host)
        error(await active.get(SETTINGS), 401)
        check(not proofs(db, user)[0], "self recovery invalidated")
        version = success(await guest.get("auth/session"))["loginVersion"]
        error(
            await guest.post(
                "auth/login", headers={"X-RC-Login": version}, json={"username": member, "password": previous}
            ),
            401,
        )
        check(
            not success(await actor.get(TICKETS))["items"] and not success(await actor.get(OPEN))["items"],
            "issuer remains signed in",
        )
        for key, ticket in tickets.items():
            payload = body(ticket, password(), "open-retry" if key == "open" else None)
            error(await guest.post(USE, json=payload), 403)
        rows = db.execute(
            "SELECT action,count(*) FROM audit WHERE action LIKE 'account.%.consume' GROUP BY action ORDER BY action"
        ).fetchall()
        check(rows == [("account.invite.consume", 2), ("account.recovery.consume", 1)], "single consumption")


async def run(root, binary, dist, scenario):
    async with AsyncExitStack() as stack:
        hosts = []
        for label in ("admin", "member") if scenario == roles else ("member",):
            host = Fixture(root / label)
            host.running = False
            host.pending = None
            host.loaded.clear()
            hosts.append(await stack.enter_async_context(host.listen()))
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with (
                login(url, cert.parent, initial) as actor,
                httpx.AsyncClient(
                    base_url=url + "/api/v2/",
                    headers={"Origin": url},
                    trust_env=False,
                    timeout=20,
                    verify=ssl.create_default_context(cafile=str(cert)),
                    event_hooks={"response": [async_response]},
                ) as guest,
            ):
                await rotate(actor, initial, password())
                await scenario(actor, guest, db, url, cert.parent, hosts)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", scenario.__name__, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    # Independent state and login budgets for the two multi-device scenarios.
    for scenario in (roles, redemption):
        for binary in (None, args.binary.resolve(strict=True)):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist, scenario))
    finish()
