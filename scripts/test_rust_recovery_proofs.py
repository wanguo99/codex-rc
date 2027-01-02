"""P0-07. Exercise stock self-registration and recovery on disposable HTTPS services."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import ssl
import tempfile

import httpx

from rust_cli import free_port
from rust_contract import async_response, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login, success
from test_rust_accounts import TICKETS, USERS, rotate
from test_rust_lifecycle import error
from test_rust_registration import REGISTER, SESSION, capability, denied
from test_rust_tickets import EMPTY, SETTINGS, settings

RECOVER = "auth/recover"
INVALID = "找回凭据不正确、已失效或未设置。"


def state(db):
    tables = ("users", "workspaces", "memberships", "account_recovery", "devices", "web_sessions", "audit")
    return [db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() for table in tables]


async def refuse(guest, db, data, reason=INVALID):
    before = state(db)
    result = await guest.post(RECOVER, json=data)
    denied(result, 403 if reason == INVALID else 422)
    check(result.json()["detail"] == reason, "recovery reason")
    check(state(db) == before, "failed recovery changed account state")


async def register(guest, db, name, password):
    reply = await guest.post(REGISTER, json=dict(username=name, password=password))
    check(reply.status_code == 201 and "x-rc-stub" not in reply.headers, "self-registration")
    check("no-store" in reply.headers["cache-control"] and "set-cookie" not in reply.headers, "private code")
    issued = success(reply)
    code = issued["code"]
    check(len(code) >= 32 and issued == dict(method="code", question=None, code=code), "one-time code")
    view = success(await guest.get(SESSION))
    capability(view, True, False)
    check(view.get("accountRecovery") is True, "anonymous recovery capability")
    check(code not in repr(view), "session disclosed registration code")
    error(await guest.get("targets"), 401)
    user, digest = db.execute(
        """SELECT u.id,r.code_digest FROM users u
           JOIN account_recovery r ON r.user_id=u.id
           JOIN workspaces w ON w.owner_id=u.id
           JOIN memberships m ON m.workspace_id=w.id AND m.user_id=u.id AND m.role='owner'
           WHERE u.username=? AND u.platform_role='user' AND u.enabled=1 AND u.must_change_password=0""",
        (name,),
    ).fetchone()
    check(digest and code not in digest, "stored registration proof")
    check(not db.execute("SELECT 1 FROM devices WHERE user_id=?", (user,)).fetchone(), "implicit device")
    check(
        db.execute(
            "SELECT user_id,device_id,outcome FROM audit WHERE action='account.register' AND object_id=?",
            (user,),
        ).fetchall()
        == [(None, None, "success")],
        "anonymous registration audit",
    )
    return user, code


async def registration_boundary(guest, db, name, password):
    # Only the fresh fixture's bootstrap administrator exists. Fail the last
    # write and then use synthetic disabled rows to check both sides of 1000.
    before = state(db)
    db.execute("""CREATE TRIGGER fail_registration BEFORE INSERT ON audit
                  WHEN NEW.action='account.register' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    denied(await guest.post(REGISTER, json=dict(username=name, password=password)), 503)
    check(state(db) == before, "partial registration after audit failure")
    db.execute("DROP TRIGGER fail_registration")
    with db:
        db.executemany(
            """INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
               VALUES(?,?,'!fixture','user',0,unixepoch())""",
            ((f"filler-{n}", f"filler-{n}") for n in range(998)),
        )
    user, code = await register(guest, db, name, password)
    check(db.execute("SELECT count(*) FROM users").fetchone() == (1000,), "last place")
    full = state(db)
    over = await guest.post(REGISTER, json=dict(username="over-capacity", password=password))
    denied(over, 409)
    check(over.json()["detail"] == "用户数量已达上限。" and state(db) == full, "registration capacity")
    return user, code


async def reset(guest, db, active, url, directory, user, data, private):
    reply = await guest.post(RECOVER, json=data)
    check(reply.status_code == 200 and success(reply) == {"accepted": True}, "reset acknowledgment")
    check("set-cookie" not in reply.headers and "x-rc-stub" not in reply.headers, "no automatic session")
    capability(success(await guest.get(SESSION)), True, False)
    error(await active.get("targets"), 401)
    for table in ("account_recovery", "web_sessions"):
        check(not db.execute(f"SELECT 1 FROM {table} WHERE user_id=?", (user,)).fetchone(), table)
    check(
        not db.execute("SELECT 1 FROM devices WHERE user_id=? AND revoked_at IS NULL", (user,)).fetchone(),
        "outstanding device",
    )
    async with login(url, directory, data["password"], data["username"].strip().lower()) as fresh:
        view = success(await fresh.get(SESSION))
        check(view["user"]["id"] == user and not view["mustChangePassword"], "same user after reset")
        check(success(await fresh.get(SETTINGS)) == EMPTY, "consumed recovery settings")
    check(
        db.execute(
            "SELECT user_id,device_id,object_id,outcome FROM audit WHERE action='account.recovery.reset'"
        ).fetchall()
        == [(None, None, user, "success")],
        "exactly one anonymous reset audit",
    )
    audit = repr(db.execute("SELECT * FROM audit").fetchall())
    check(all(secret not in audit for secret in [*private, data["password"]]), "private recovery audit")


async def member(guest, db, url, directory, method):
    name = f"fixture-member-{method}"
    password = secrets.token_urlsafe(24)
    signup = registration_boundary if method == "code" else register
    user, code = await signup(guest, db, name, password)
    replacement = dict(username=f"  {name.upper()} ", password=secrets.token_urlsafe(24))
    private = [password, code]
    async with login(url, directory, password, name) as actor:
        check(success(await actor.get(SETTINGS)) == dict(method="code", question=None), "no code readback")
        check(not success(await actor.get("targets"))["items"], "empty workspace")
        error(await actor.get(USERS), 403)
        if method == "code":
            data = dict(replacement, code=code)
            await refuse(guest, db, dict(data, question="imaginary-place"))
            await refuse(guest, db, dict(data, password=name.upper()), "新密码不能与当前密码或用户名相同。")
            await refuse(guest, db, dict(data, password=password), "新密码不能与当前密码相同。")
        else:
            answer = secrets.token_urlsafe(24)
            question = "personal-phrase"
            form = dict(method=method, question=question, answer=f"  {answer} ")
            saved = success(await actor.post(SETTINGS, json=form))
            check(
                success(await actor.get(SETTINGS)) == dict(method=method, question=question), "safe settings"
            )
            private.append(answer)
            data = dict(replacement, question=question, answer=f"\t{answer}\n")
            await refuse(guest, db, dict(data, code=code))
            if method == "question":
                check(saved["code"] is None, "question only")
                await refuse(guest, db, dict(data, question="imaginary-character"))
                await refuse(guest, db, dict(replacement, answer=answer))
                await refuse(guest, db, dict(data, password=f" {answer} "), "新密码不能与找回答案相同。")
            else:
                check(saved["code"] and saved["code"] != code, "replaced code")
                private.append(saved["code"])
                await refuse(guest, db, data)
                await refuse(guest, db, dict(replacement, code=saved["code"]))
                data["code"] = saved["code"]
                await refuse(guest, db, dict(data, answer=secrets.token_urlsafe(24)))
        await reset(guest, db, actor, url, directory, user, data, private)
        if method == "code":
            await refuse(guest, db, dict(data, password=secrets.token_urlsafe(24)))


async def administrator(guest, db, url, directory, initial):
    password = secrets.token_urlsafe(24)
    async with login(url, directory, initial) as actor:
        admin = (await rotate(actor, initial, password))["user"]["id"]
        code, answer = await settings(actor, password, True)
        first_password, second_password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        _, first = await register(guest, db, "fixture-first", first_password)
        user, second = await register(guest, db, "fixture-second", second_password)
        private = [initial, password, code, answer, first, second, first_password, second_password]
        for route in (USERS, TICKETS):
            listing = success(await actor.get(route))
            check(all(value not in repr(listing) for value in private), "private admin listing")
        replacement = secrets.token_urlsafe(24)
        await refuse(guest, db, dict(username="fixture-second", code=first, password=replacement))
        success(await actor.patch(f"{USERS}/{user}", json={"enabled": False}))
        await refuse(guest, db, dict(username="fixture-second", code=second, password=replacement))
        data = dict(username="admin", question="imaginary-place", answer=answer, password=replacement)
        await refuse(guest, db, data)
        data["code"] = code
        await reset(guest, db, actor, url, directory, admin, data, private)


async def run(binary, dist):
    # Each case starts with a fresh store and stays within the five-request
    # recovery budget. No remote host, stored browser profile or SSH fixture.
    for method in ("code", "question", "both", "admin"):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            root = Path(tmp)
            port = free_port()
            url = f"https://127.0.0.1:{port}"
            if binary:
                profile = root / "test.toml"
                profile.write_text(f"port={port}\nconfig_dir='state'\npublic_registration=true\n")
                profile.chmod(0o600)
                service = start_rust(root, port, binary)
            else:
                service = start_python(root, port, dist, public_registration=True)
            with (
                service as (initial, cert, path),
                closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
            ):
                db.execute("PRAGMA foreign_keys=ON")
                async with httpx.AsyncClient(
                    base_url=url + "/api/v2/",
                    headers={"Origin": url},
                    trust_env=False,
                    verify=ssl.create_default_context(cafile=str(cert)),
                    timeout=20,
                    event_hooks={"response": [async_response]},
                ) as guest:
                    if method == "admin":
                        await administrator(guest, db, url, cert.parent, initial)
                    else:
                        await member(guest, db, url, cert.parent, method)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
            print("PASS", "Rust" if binary else "Python", "recovery", method, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        asyncio.run(run(binary, args.dist.resolve(strict=True)))
    finish()
