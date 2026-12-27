"""P0-01C and P0-02C. Compare account controls on newly bootstrapped loopback services."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, Fixture, login, success


USERS = "admin/users"
TICKETS = "admin/account-tickets"
OPEN = "admin/open-invitations"


async def rotate(client, previous, password):
    check(success(await client.get("auth/session"))["mustChangePassword"], "initial password")
    success(await client.post("auth/password", json={"currentPassword": previous, "newPassword": password}))
    old = client.headers.pop("X-RC-Device")
    view = success(await client.get("auth/session"))
    client.headers["X-RC-Device"] = view["deviceId"]
    check((await client.get("auth/session", headers={"X-RC-Device": old})).status_code == 401, "old device")
    return view


async def provision(url, root, initial, passwords):
    async with login(url, root, initial) as actor:
        view = await rotate(actor, initial, passwords["admin"])
        check(view["user"]["platformRole"] == "admin", "profile")
        check(view.get("accountTickets") is True, "ticket capability")
        check(view.get("accountRecovery") is True, "recovery capability")
        subject = USERS + "/" + view["user"]["id"]
        temporary = secrets.token_urlsafe(20)
        body = {"username": " Worker ", "password": temporary}
        for change in ({"password": "bad"}, {"username": " " * 40 + "abc"}, {"platformRole": None}):
            check((await actor.post(USERS, json=body | change)).status_code == 422, "invalid creation")
        worker = success(await actor.post(USERS, json=body))
        check(worker["username"] == "worker" and worker["platformRole"] == "user", "canonical username")
        check((await actor.post(USERS, json=body)).status_code == 409, "duplicate account")
        backup = {"username": "backup", "password": temporary, "platformRole": "admin"}
        success(await actor.post(USERS, json=backup))
        check((await actor.patch(subject, json={"enabled": False})).status_code == 409, "unready backup")
        async with login(url, root, temporary, "worker") as client:
            check((await client.get(USERS)).status_code == 403, "forced change")
            profile = await rotate(client, temporary, passwords["worker"])
            check(profile["workspace"]["id"] != view["workspace"]["id"], "private workspace")
            check(profile["user"]["id"] == worker["id"], "account profile")
            stale = await client.get("auth/session", headers={"X-RC-Device": view["deviceId"]})
            check(stale.status_code == 401 and "user" not in stale.json(), "sensitive identity replacement")
            check(not success(await client.get("targets"))["items"], "empty workspace")
            for path in (USERS, OPEN, TICKETS):
                check((await client.get(path)).status_code == 403, "admin read")
            check((await client.post(USERS, json=body)).status_code == 403, "admin write")
        async with login(url, root, temporary, "backup") as client:
            await rotate(client, temporary, passwords["backup"])


def seed_offline(path):
    # Only a disposable service, after it stopped. Neither implementation issues
    # these synthetic tickets. The metadata includes expired and unrelated rows.
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        users = dict(db.execute("SELECT username,id FROM users"))
        check(len(users) == 3, "failed writes created no users")
        check(
            db.execute("SELECT count(*) FROM audit WHERE action='user.create'").fetchone()[0] == 2,
            "creation audit",
        )
        now = int(time.time())
        db.execute(
            "INSERT INTO users VALUES(?,?,?,'user',0,?,0,?)", (str(uuid4()), "departed", "disabled", now, now)
        )
        tickets = []
        for index, (issuer, name, seconds) in enumerate(
            (
                ("admin", "invited", 1800),
                ("admin", "worker", 600),
                ("admin", None, 800),
                ("admin", "expired", -100),
                ("backup", "other", 1100),
                ("backup", None, 700),
            )
        ):
            ident = str(uuid4())
            purpose = "recovery" if name == "worker" else "invite"
            tickets.append(
                (
                    ident,
                    purpose,
                    name or "!o:" + ident,
                    users.get(name),
                    users[issuer],
                    f"dummy-{index}",
                    now + seconds,
                )
            )
        db.executemany("INSERT INTO account_tickets VALUES(?,?,?,?,?,?,?)", tickets)
        db.execute(
            """CREATE TRIGGER simulate_audit_error BEFORE INSERT ON audit
               WHEN NEW.action='user.disabled' AND NEW.object_id=(SELECT id FROM users WHERE username='worker')
               BEGIN SELECT RAISE(ABORT,'isolated error'); END"""
        )
        return tickets


async def ticket_checks(client, tickets):
    result = await client.get(TICKETS)
    check("x-rc-stub" not in result.headers, "real list")
    check(
        success(result)["items"]
        == [
            dict(id=row[0], username=row[2], purpose=row[1], expiresAt=row[-1])
            for row in (tickets[1], tickets[0])
        ],
        "issuer, expiry, order and metadata",
    )
    check(
        success(await client.get(OPEN))["items"] == [dict(id=tickets[2][0], expiresAt=tickets[2][-1])],
        "open invite",
    )
    foreign = await client.delete(TICKETS + "/" + tickets[4][0])
    check(foreign.status_code == 404, "only the issuer can revoke")
    duplicate = {"username": "invited", "purpose": "invite"}
    check((await client.post(TICKETS, json=duplicate)).status_code == 409, "duplicate ticket")
    replacement = success(await client.post(TICKETS, json=duplicate | {"username": "expired"}))
    check(replacement["id"] != tickets[3][0], "expired name can be reissued")
    current = success(await client.get(TICKETS))["items"]
    check([row["id"] for row in current if row["username"] == "expired"] == [replacement["id"]], "reissued")
    success(await client.delete(TICKETS + "/" + replacement["id"]))
    for value in (299, 2592001, 300.0, "300", True):
        response = await client.post(OPEN, json={"expiresInSeconds": value})
        check(response.status_code == 422 and response.json()["code"] == "INVALID_REQUEST", "strict duration")
    for value in (300, 2592000):
        response = await client.post(OPEN, json={"expiresInSeconds": value})
        check(response.status_code == 201, "open invitation")
        success(await client.delete(TICKETS + "/" + response.json()["id"]))


def fill_offline(path, issuer):
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        check(db.execute("SELECT count(*) FROM account_tickets").fetchone()[0] == 2, "revoked issuer")
        check(db.execute("SELECT enabled FROM users WHERE username='worker'").fetchone()[0], "rollback")
        db.executemany(
            "INSERT INTO users VALUES(?,?,?,'user',0,0,0,NULL)",
            ((str(uuid4()), f"disabled-{i}", "unused") for i in range(996)),
        )
        db.executemany(
            "INSERT INTO account_tickets VALUES(?,'invite',?,NULL,?,?,?)",
            ((str(uuid4()), f"pending-{i}", issuer, f"inert-{i}", time.time() + 1800) for i in range(998)),
        )


async def probe(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    passwords = {name: secrets.token_urlsafe(24) for name in ("admin", "backup", "worker")}
    host = Fixture(root / "host")
    host.loaded.clear()
    host.pending = None
    host.running = False
    async with host.listen():
        pins = root / "known_hosts"
        pins.write_bytes((host.root / "known_hosts").read_bytes())
        pins.chmod(0o600)

        def start():
            return start_rust(root, port, binary) if binary else start_python(root, port, dist)

        with start() as (initial, cert, path):
            await provision(url, cert.parent, initial, passwords)
        tickets = seed_offline(path)
        with start() as (_, cert, path):
            async with login(url, cert.parent, passwords["admin"]) as actor:
                users = success(await actor.get(USERS))["items"]
                check(
                    [u["username"] for u in users] == ["admin", "backup", "departed", "worker"], "user order"
                )
                check(users[2]["departed"] and not users[2]["enabled"], "departed state")
                check(
                    all(
                        set(u)
                        == {
                            "id",
                            "username",
                            "platformRole",
                            "enabled",
                            "createdAt",
                            "mustChangePassword",
                            "departed",
                        }
                        for u in users
                    ),
                    "safe list fields",
                )
                await ticket_checks(actor, tickets)
                failed = await actor.patch(USERS + "/" + users[3]["id"], json={"enabled": False})
                check(failed.status_code == 503, "audit failure")
                check(
                    success(await actor.post(ENROLL, json=host.enrollment(remember=False)))["state"]
                    == "online",
                    "isolated SSH",
                )
                check(bool(host.channels), "channel opened")
                subject = USERS + "/" + users[0]["id"]
                check(
                    not success(await actor.patch(subject, json={"enabled": False}))["enabled"],
                    "ready successor",
                )
                check((await actor.get(USERS)).status_code == 401, "disabled account")
                async with asyncio.timeout(4):
                    while host.channels:
                        await asyncio.sleep(0.05)
        # Disabling the issuer revokes its tickets. Seed a full budget for the surviving admin.
        fill_offline(path, users[1]["id"])
        with start() as (_, cert, path):
            async with login(url, cert.parent, passwords["backup"], "backup") as actor:
                check(len(success(await actor.get(USERS))["items"]) == 1000, "list limit")
                response = await actor.post(
                    USERS, json={"username": "overflow", "password": secrets.token_urlsafe(20)}
                )
                check(response.status_code == 422, "user capacity")
                check((await actor.post(OPEN, json={})).status_code == 409, "ticket capacity")
                check(
                    (await actor.patch(USERS + "/" + users[1]["id"], json={"enabled": False})).status_code
                    == 409,
                    "final admin",
                )
                # Two eligible admins simultaneously try to disable themselves.
                first, second = (USERS + "/" + u["id"] for u in users[:2])
                success(await actor.patch(first, json={"enabled": True}))
                async with login(url, cert.parent, passwords["admin"]) as peer:
                    replies = await asyncio.gather(
                        peer.patch(first, json={"enabled": False}),
                        actor.patch(second, json={"enabled": False}),
                    )
                    check(sorted(r.status_code for r in replies) == [200, 409], "one ready admin survives")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            check(
                db.execute("SELECT count(*) FROM users WHERE enabled=1 AND platform_role='admin'").fetchone()[
                    0
                ]
                == 1,
                "ready admin",
            )
            check(db.execute("SELECT count(*) FROM users").fetchone()[0] == 1000, "no overflow")
            check(
                db.execute("SELECT count(*) FROM audit WHERE action='user.disabled'").fetchone()[0] == 2,
                "disable audit",
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory(prefix="rc-acct-") as tmp:
            with private_environment(Path(tmp)):
                asyncio.run(probe(Path(tmp), binary, args.dist.resolve(strict=True)))
        print("PASS", "Rust" if binary else "Python reference")
    finish()


if __name__ == "__main__":
    main()
