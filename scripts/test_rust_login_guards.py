"""P0-05B. Login issuance and admission with synthetic local accounts only."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import ssl
import time

from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
import httpx

from codex_rc.passwords import needs_upgrade, verify_password
from rust_diff import check
from test_rust_auth import change, expect, login, refresh, run, sessions
from test_rust_login import submit


def encoded(password, *, strong=False):
    return Argon2id(
        salt=secrets.token_bytes(16),
        length=32,
        iterations=4 if strong else 1,
        lanes=1,
        memory_cost=65536 if strong else 8192,
    ).derive_phc_encoded(password.encode())


def stored(db, name="admin"):
    return db.execute("SELECT password_hash FROM users WHERE username=?", (name,)).fetchone()[0]


def denied(response, status, detail):
    expect(response, status, f"HTTP_{status}")
    check(response.json()["detail"] == detail, "unexpected rejection reason")
    check("set-cookie" not in response.headers, "cookie issued on denial")


def upgrade(client, db, initial):
    old = encoded(initial)
    db.execute("UPDATE users SET password_hash=? WHERE username='admin'", (old,))
    login(client(), secrets.token_urlsafe(24), rejected=True)
    check(stored(db) == old and not sessions(db), "failed login changed hash")
    db.execute("""CREATE TRIGGER fail_session BEFORE INSERT ON web_sessions
        BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
    failed = expect(submit(client(), "admin", initial), 503, "HTTP_503")
    check("set-cookie" not in failed.headers and not sessions(db), "issued on failure")
    check(stored(db) == old, "hash upgrade escaped failed issuance")
    db.execute("DROP TRIGGER fail_session")
    first = client()
    device = login(first, initial)
    updated = stored(db)
    check(updated != old and not needs_upgrade(updated) and verify_password(initial, updated), "upgrade")
    login(client(), initial)
    check(stored(db) == updated, "unnecessary rewrite")
    strong = encoded(initial, strong=True)
    db.execute("UPDATE users SET password_hash=? WHERE username='admin'", (strong,))
    login(client(), initial)
    check(stored(db) == strong, "downgraded stronger parameters")

    # At commit this one newly issued device is already invalid. Do not
    # deliver a cookie or log success, and do not displace an earlier device.
    db.execute("""CREATE TRIGGER retire_new AFTER INSERT ON web_sessions
        BEGIN UPDATE devices SET revoked_at=unixepoch() WHERE id=NEW.device_id; END""")
    denied(submit(client(), "admin", initial), 401, "账户状态已变化。")
    check(refresh(first) == device, "prior session displaced")
    count = db.execute("SELECT count(*) FROM audit WHERE action='login' AND outcome='success'").fetchone()
    check(count == (3,), "false success audit")


def contention(client, db, initial):
    owner = client()
    login(owner, initial)
    expect(change(owner, initial, secrets.token_urlsafe(24)), 200)
    refresh(owner)
    password = secrets.token_urlsafe(24)
    expect(owner.post("admin/users", json={"username": "worker", "password": password}), 201)
    previous = sessions(db)
    # BEGIN IMMEDIATE leaves the last committed password readable but
    # prevents issuance. A queued request must re-read after getting a slot.
    replacement = encoded(secrets.token_urlsafe(24), strong=True)
    db.execute("UPDATE users SET password_hash=? WHERE username='worker'", (encoded(password),))
    before = stored(db, "worker")
    for disable, readers in [(True, 1), (False, 4)]:
        actors = [client() for _ in range(readers)]
        for actor in actors:
            actor.headers["X-RC-Login"] = expect(actor.get("auth/session"), 200).json()["loginVersion"]
        with ThreadPoolExecutor(readers) as pool:
            db.execute("BEGIN IMMEDIATE")
            try:
                if disable:
                    db.execute("UPDATE users SET enabled=0 WHERE username='worker'")
                else:
                    db.execute("UPDATE users SET password_hash=? WHERE username='worker'", (replacement,))
                waiting = [
                    pool.submit(actor.post, "auth/login", json={"username": "worker", "password": password})
                    for actor in actors
                ]
                time.sleep(0.9)
                check(not any(f.done() for f in waiting), "request ended before issuance")
            finally:
                db.commit()
            replies = [task.result(timeout=8) for task in waiting]
        conflicts = sum(reply.status_code == 409 for reply in replies)
        check(conflicts == min(readers, 2), f"expected two-slot admission, saw {conflicts} conflicts")
        for reply in replies:
            if reply.status_code == 409:
                denied(reply, 409, "登录期间账户状态已变化，请使用当前密码重新登录。")
            else:
                denied(reply, 401, "用户名或密码不正确。")
        check(sessions(db) == previous, "issued from stale login record")
        check(stored(db, "worker") == (before if disable else replacement), "overwrote changed password")
        if disable:
            db.execute("UPDATE users SET enabled=1 WHERE username='worker'")


def admission(client, db, initial):
    admin = client()
    login(admin, initial)
    password = secrets.token_urlsafe(24)
    expect(change(admin, initial, password), 200)
    refresh(admin)
    for n in range(5):
        expect(admin.post("admin/users", json={"username": f"worker-{n}", "password": password}), 201)
    for _ in range(6):
        expect(admin.post("auth/confirm", json={"password": password}), 200)
    reason = "登录尝试过多，请稍候。"
    denied(admin.post("auth/confirm", json={"password": password}), 429, reason)

    # Only bind local source addresses on Linux loopback. Every submitted
    # credential is correct and each request uses a fresh browser context.
    state = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    tls = ssl.create_default_context(cafile=str(state / "tls.crt"))

    def attempt(source, worker, limited=False):
        transport = httpx.HTTPTransport(verify=tls, local_address=f"127.0.0.{source}", trust_env=False)
        with httpx.Client(
            base_url=admin.base_url,
            headers={"Origin": admin.headers["Origin"]},
            transport=transport,
            trust_env=False,
        ) as actor:
            response = submit(actor, f"worker-{worker}", password)
            if limited:
                denied(response, 429, reason)
            else:
                expect(response, 200)

    for user in [0] * 8 + [1] * 4:
        attempt(1, user)
    attempt(1, 2, limited=True)
    for user in [1] * 4 + [2] * 8 + [3] * 8:
        attempt(2, user)
    attempt(3, 4, limited=True)
    check(len(sessions(db)) == 33, "unexpected session count")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for scenario in (upgrade, contention, admission):
        for binary in (None, args.binary.resolve(strict=True)):
            run(scenario, binary, args.dist.resolve(strict=True))
