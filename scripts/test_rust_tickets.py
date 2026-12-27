"""P0-02C. Compare account tickets and personal recovery settings on private fixtures."""

import argparse
import asyncio
from contextlib import closing
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
import tempfile
import time

import httpx

from rust_cli import free_port
from rust_contract import async_response, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, Fixture, login, success
from test_rust_accounts import OPEN, TICKETS, USERS, rotate

USE = "auth/account-tickets/consume"
SETTINGS = "auth/recovery-settings"
EMPTY = {"method": None, "question": None}


async def deep_links(url, directed, open_ticket):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_ticket_browser.mjs")),
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    data = json.dumps({"url": url, "directed": directed, "open": open_ticket}).encode()
    try:
        await asyncio.wait_for(proc.communicate(data), timeout=45)
        check(proc.returncode == 0, "stock invitation links")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def settings(client, password, admin):
    check(success(await client.get(SETTINGS)) == EMPTY, "empty settings")
    answer = secrets.token_urlsafe(30)
    question = dict(method="question", question="imaginary-place", answer=answer)
    for bad in (
        dict(method="code", answer=answer),
        dict(method="both"),
        question | {"answer": password, "method": "both"},
        question | {"question": "invalid"},
        question | {"answer": " " * 20},
    ):
        check((await client.post(SETTINGS, json=bad)).status_code == 422, "invalid configuration")
    for method in ("question", "code", "both"):
        body = dict(method=method) if method == "code" else question | {"method": method}
        response = await client.post(SETTINGS, json=body)
        if admin and method == "question":
            check(response.status_code == 422, "admin must keep code")
            continue
        saved = success(response)
        code = saved.pop("code")
        check(bool(code) == (method != "question"), "code presence")
        check(saved == {"method": method, "question": body.get("question")}, "saved shape")
        check(success(await client.get(SETTINGS)) == saved, "safe readback")
    rotated = success(await client.post(SETTINGS, json=body))
    check(rotated["code"] != code, "code rotation")
    return rotated["code"], answer


async def issue(actor, name, purpose="invite"):
    start = time.time()
    response = await actor.post(TICKETS, json={"username": name, "purpose": purpose})
    check(response.status_code == 201, "issue")
    result = success(response)
    duration = 86400 if purpose == "invite" else 900
    check(start <= result["expiresAt"] - duration <= time.time(), "duration")
    check(result["username"] == name.strip().lower(), "name")
    check(result["code"] not in (await actor.get(TICKETS)).text, "no plaintext readback")
    return result


def body(ticket, password, name=None):
    return {
        "username": name or ticket["username"],
        "purpose": ticket.get("purpose", "invite"),
        "code": ticket["code"],
        "password": password,
    }


async def invitations(actor, guest, url, directory):
    password = secrets.token_urlsafe(24)
    ticket = await issue(actor, " Newuser ")
    open_ticket = success(await actor.post(OPEN, json={}))
    other = success(await actor.post(OPEN, json={}))
    check(open_ticket["id"] != other["id"] and open_ticket["code"] != other["code"], "unique open tickets")
    await deep_links(url, ticket, open_ticket)
    success(await actor.delete(TICKETS + "/" + other["id"]))
    check((await guest.post(USE, json=body(other, password, "revoked"))).status_code == 403, "revoked")
    check((await guest.post(USE, json=body(open_ticket, password, "newuser"))).status_code == 409, "reserved")
    check((await guest.post(USE, json=body(open_ticket, password, "admin"))).status_code == 409, "occupied")
    payload = body(open_ticket, password, "worker")
    check(
        (await guest.post(USE, json=payload | {"platformRole": "admin"})).status_code == 422, "no role input"
    )
    check(success(await guest.post(USE, json=payload)) == {"accepted": True}, "open consumed")
    payload = body(ticket, password)
    check((await guest.post(USE, json=payload | {"purpose": "recovery"})).status_code == 403, "wrong purpose")
    check((await guest.post(USE, json=payload | {"username": "other"})).status_code == 403, "wrong name")
    replies = await asyncio.gather(*(guest.post(USE, json=payload) for _ in range(2)))
    check(sorted(r.status_code for r in replies) == [200, 403], "one concurrent redemption")
    check(not success(await guest.get("auth/session"))["authenticated"], "no automatic login")
    async with login(url, directory, password, "newuser") as client:
        view = success(await client.get("auth/session"))
        check(not view["mustChangePassword"] and view["user"]["platformRole"] == "user", "ordinary user")
        check(not success(await client.get("targets"))["items"], "empty workspace")
    return password


async def admin_reset(actor, guest, url, directory, password, host):
    req = {"purpose": "recovery", "username": "admin"}
    check((await actor.post(TICKETS, json=req)).status_code == 409, "admin not eligible")
    check(
        (await actor.post(TICKETS, json=req | {"expiresInSeconds": 900})).status_code == 422, "fixed duration"
    )
    async with login(url, directory, password, "worker") as worker:
        await settings(worker, password, False)
        check(
            success(await worker.post(ENROLL, json=host.enrollment(remember=False)))["state"] == "online",
            "online",
        )
        ticket = await issue(actor, "worker", "recovery")
        check((await guest.post(USE, json=body(ticket, password))).status_code == 422, "same password")
        new = secrets.token_urlsafe(24)
        payload = body(ticket, new)
        check(success(await guest.post(USE, json=payload)) == {"accepted": True}, "reset")
        check((await guest.post(USE, json=payload)).status_code == 403, "replay")
        check((await worker.get(SETTINGS)).status_code == 401, "device revoked")
        async with asyncio.timeout(5):
            while host.channels:
                await asyncio.sleep(0.05)
    async with login(url, directory, new, "worker") as worker:
        check(success(await worker.get(SETTINGS)) == EMPTY, "prior recovery removed")
    check(success(await actor.get("auth/session"))["authenticated"], "issuer retained")


def offline(path, recovery_code, answer, ticket):
    # The private fixture is stopped. Compare exact keyed formats and inject
    # local audit failures without disclosing secrets or touching live state.
    key = (path.parent / "session-key").read_bytes()

    def digest(purpose, code):
        return hmac.digest(key, f"codex-rc:account:{purpose}:{code}".encode(), "sha256").hex()

    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        check(db.execute("SELECT count(*) FROM users").fetchone()[0] == 3, "one account each")
        check(db.execute("SELECT count(*) FROM memberships").fetchone()[0] == 3, "one workspace each")
        check(
            db.execute("SELECT count(*) FROM audit WHERE action LIKE 'account.%.consume'").fetchone()[0] == 3,
            "consumption audit",
        )
        rows = db.execute("SELECT code_digest,answer_hash FROM account_recovery").fetchall()
        check(len(rows) == 1 and rows[0][0] == digest("self-recovery", recovery_code), "self digest")
        check(rows[0][1].startswith("$argon2id$") and answer not in rows[0][1], "answer hash")
        check(
            db.execute("SELECT digest FROM account_tickets").fetchall()
            == [(digest("invite", ticket["code"]),)],
            "ticket digest",
        )
        db.execute("""CREATE TRIGGER refuse_test_consumption BEFORE INSERT ON audit
                      WHEN NEW.action IN ('account.invite.consume','account.recovery.configure')
                      BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        return rows


async def probe(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    host = Fixture(root / "ssh")
    host.loaded.clear()
    host.running = False
    host.pending = None
    async with host.listen():
        pins = root / "known_hosts"
        pins.write_bytes((host.root / "known_hosts").read_bytes())
        pins.chmod(0o600)

        def start():
            return start_rust(root, port, binary) if binary else start_python(root, port, dist)

        def guest(cert):
            return httpx.AsyncClient(
                base_url=url + "/api/v2/",
                headers={"Origin": url},
                trust_env=False,
                verify=ssl.create_default_context(cafile=str(cert)),
                timeout=20,
                event_hooks={"response": [async_response]},
            )

        with start() as (initial, cert, path):
            async with login(url, cert.parent, initial) as actor, guest(cert) as client:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                policy = success(await client.get("auth/session"))
                check(
                    policy["accountTickets"] and bool(policy.get("accountRecovery")) == (binary is None),
                    "public capabilities",
                )
                code, answer = await settings(actor, password, True)
                chosen = await invitations(actor, client, url, cert.parent)
                await admin_reset(actor, client, url, cert.parent, chosen, host)
                ticket = await issue(actor, "rollback")
        recovery_before = offline(path, code, answer, ticket)
        with start() as (_, cert, path):
            async with guest(cert) as client:
                response = await client.post(USE, json=body(ticket, secrets.token_urlsafe(24)))
                check(response.status_code == 503, "audit failure")
            async with login(url, cert.parent, password) as actor:
                response = await actor.post(SETTINGS, json={"method": "code"})
                check(response.status_code == 503 and "method" not in response.json(), "configure audit")
                check(success(await actor.get(SETTINGS))["method"] == "both", "configuration rolled back")
                check(len(success(await actor.get(USERS))["items"]) == 3, "creation rolled back")
                check(success(await actor.get(TICKETS))["items"][0]["id"] == ticket["id"], "ticket restored")

        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            check(
                db.execute("SELECT code_digest,answer_hash FROM account_recovery").fetchall()
                == recovery_before,
                "both proofs rolled back",
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory(prefix="rc-ticket-") as tmp, private_environment(Path(tmp)):
            asyncio.run(probe(Path(tmp), binary, args.dist.resolve(strict=True)))
        print("PASS", "Rust" if binary else "Python reference")
    finish()


if __name__ == "__main__":
    main()
