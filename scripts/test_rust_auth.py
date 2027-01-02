"""P0-01B auth parity. Exercise only child processes with fresh, disposable state."""

import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
import json
from pathlib import Path
import secrets
import sqlite3
import ssl
import tempfile
from time import monotonic

import httpx

from rust_cli import free_port
from rust_diff import private_environment, start_rust
from rust_diff_python import start_python
from rust_fixture import workbench


def expect(reply, status, code=None):
    # Only report fixed labels, never credentials or server-supplied text.
    assert reply.status_code == status, (reply.request.url.path, reply.status_code, status)
    if code:
        assert reply.json()["code"] == code, (reply.request.url.path, code)
        assert set(reply.json()) == {"detail", "code", "requestId"}
    return reply


def login(client, password, name="admin", *, rejected=False):
    version = client.get("auth/session").json()["loginVersion"]
    reply = client.post(
        "auth/login", headers={"X-RC-Login": version}, json={"username": name, "password": password}
    )
    if rejected:
        expect(reply, 401, "HTTP_401")
        return
    expect(reply, 200)
    return refresh(client)


def refresh(client):
    client.headers.pop("X-RC-Device", None)
    session = expect(client.get("auth/session"), 200).json()
    assert session["authenticated"]
    client.headers["X-RC-Device"] = session["deviceId"]
    return session["deviceId"]


def change(client, current, new, **extra):
    return client.post("auth/password", json=dict(currentPassword=current, newPassword=new, **extra))


def sessions(db):
    return {
        key: (issued, expires, digest)
        for key, issued, expires, digest in db.execute(
            "SELECT device_id,issued_at,expires_at,digest FROM web_sessions"
        )
    }


def seen(db, client, device):
    def last():
        return db.execute("SELECT last_seen FROM devices WHERE id=?", (device,)).fetchone()[0]

    assert last() is None
    db.execute("UPDATE devices SET created_at=created_at-301 WHERE id=?", (device,))
    db.executescript("""
        CREATE TABLE touches (touch REAL);
        CREATE TRIGGER count_seen AFTER UPDATE OF last_seen ON devices
        BEGIN INSERT INTO touches VALUES(NEW.last_seen); END;
    """)
    with ThreadPoolExecutor(4) as pool:
        assert all(result.status_code == 200 for result in pool.map(client.get, ["targets"] * 4))
    updated = last()
    assert updated is not None
    expect(client.get("targets"), 200)
    assert last() == updated
    assert db.execute("SELECT count(*) FROM touches").fetchone() == (1,)


def account(client, db, initial):
    owner, peer = client(), client()
    wrong, new = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    login(peer, wrong, "absent-user", rejected=True)
    original = login(owner, initial)
    expect(owner.post("auth/confirm", json={"password": initial}), 403, "HTTP_403")
    expect(change(owner, initial, "short"), 422, "INVALID_REQUEST")
    expect(change(owner, initial, "x" * 257), 422, "INVALID_REQUEST")
    expect(change(owner, wrong, new), 403, "HTTP_403")
    expect(change(owner, initial, initial), 422, "HTTP_422")
    assert list(sessions(db)) == [original]
    reply = expect(change(owner, initial, new), 200)
    assert sum("Max-Age=2592000" in line for line in reply.headers.get_list("set-cookie")) == 2
    expect(owner.get("targets"), 401, "AUTH_REQUIRED")
    current = refresh(owner)
    assert current != original and original not in sessions(db)
    second = login(peer, new)
    seen(db, owner, current)

    before = sessions(db)
    expect(owner.post("auth/confirm", json={"password": wrong}), 403, "HTTP_403")
    assert sessions(db) == before
    reply = expect(owner.post("auth/confirm", json={"password": new}), 200)
    assert reply.json() == {"accepted": True} and "set-cookie" not in reply.headers
    after = sessions(db)
    assert after[second] == before[second]
    assert after[current][0] > before[current][0] and after[current][1:] == before[current][1:]
    expect(client().post("auth/logout"), 422, "INVALID_REQUEST")
    expect(owner.post("auth/logout", headers={"X-RC-Device": second}), 401, "AUTH_REQUIRED")
    for _ in range(2):
        reply = expect(owner.post("auth/logout"), 200)
        assert reply.json() == {"authenticated": False} and "set-cookie" not in reply.headers
    expect(owner.get("targets"), 401, "AUTH_REQUIRED")
    expect(peer.get("targets"), 200)
    assert list(sessions(db)) == [second]
    db.execute("UPDATE web_sessions SET expires_at=0")
    expect(peer.post("auth/logout"), 200)
    expect(peer.get("targets"), 401, "AUTH_REQUIRED")
    rows = db.execute(
        "SELECT user_id,device_id,action,outcome FROM audit WHERE action IN "
        "('login','password.change','identity.confirm','logout') ORDER BY id"
    ).fetchall()
    user = db.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
    assert rows == [
        (None, None, "login", "rejected"),
        (user, original, "login", "success"),
        (user, original, "password.change", "rejected"),
        (user, original, "password.change", "success"),
        (user, second, "login", "success"),
        (user, current, "identity.confirm", "rejected"),
        (user, current, "identity.confirm", "success"),
        (user, current, "logout", "success"),
    ]
    assert not any(
        secret in str(db.execute("SELECT * FROM audit").fetchall()) for secret in (wrong, new, initial)
    )


def issuance_conflict(client, db, initial):
    admin, first, second = client(), client(), client()
    login(admin, initial)
    expect(change(admin, initial, secrets.token_urlsafe(24)), 200)
    refresh(admin)
    name, old, new = "fixture-strasse", secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    expect(admin.post("admin/users", json={"username": name, "password": old}), 201)
    original = login(first, old, name)
    peer = login(second, old, name)
    expect(change(first, old, "FIXTURE-Straße"), 422, "HTTP_422")
    # A failed audit insert must roll the whole password transaction back.
    db.executescript("""
        CREATE TRIGGER reject_audit BEFORE INSERT ON audit
        WHEN NEW.action='password.change' AND NEW.outcome='success'
        BEGIN SELECT RAISE(ABORT, 'fixture'); END;
    """)
    before = sessions(db)
    expect(change(first, old, new), 503, "HTTP_503")
    assert sessions(db) == before
    db.execute("DROP TRIGGER reject_audit")
    # Change the browser revision as the first transaction commits. Reissuing
    # must fail without undoing the password, device revocations or the audit.
    db.executescript("""
        CREATE TRIGGER browser_changed AFTER UPDATE OF password_hash ON users
        BEGIN UPDATE browser_logins SET version='changed'; END;
    """)
    failed = expect(change(first, old, new), 409, "HTTP_409")
    assert "密码已更新" in failed.json()["detail"] and "set-cookie" not in failed.headers
    assert not {original, peer}.intersection(sessions(db))
    for browser in (first, second):
        expect(browser.get("targets"), 401, "AUTH_REQUIRED")
    assert db.execute(
        "SELECT outcome FROM audit WHERE device_id=? AND action='password.change'", (original,)
    ).fetchall() == [("success",)]
    login(client(), old, name, rejected=True)
    assert login(client(), new, name) not in (original, peer)


async def ping_budget(browser, root, *, blocked):
    async with (
        asyncio.timeout(8),
        workbench(browser, browser.headers["Origin"], root, browser.headers["X-RC-Device"]) as ws,
    ):
        await ws.send(json.dumps({"type": "workbench.ping", "sequence": 1}))
        if blocked:
            await ws.wait_closed()
            assert ws.close_code == 1013
        else:
            while json.loads(await ws.recv())["type"] != "workbench.pong":
                pass


def budgets(client, db, initial):
    # One password change consumes one user slot on an already retired device.
    admin = client()
    login(admin, initial)
    password, other = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    expect(change(admin, initial, password, remember=False), 200)
    current = refresh(admin)
    issued, expires, _ = sessions(db)[current]
    assert abs((expires - issued) - 28800) < 2
    expect(admin.post("admin/users", json={"username": "other-user", "password": other}), 201)
    devices = [admin, client(), client(), client()]
    for c in devices[1:]:
        login(c, password)
    peer = client()
    login(peer, other, "other-user")
    expect(change(peer, other, secrets.token_urlsafe(24)), 200)
    refresh(peer)
    start = monotonic()
    # The first device has already created the other user. A rejected request
    # must not consume an account slot. The fourth device has no prior reads.
    root = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    asyncio.run(ping_budget(admin, root, blocked=False))
    for c, remaining in zip(devices, [598, 600, 599, 0], strict=True):
        with ThreadPoolExecutor(8) as pool:
            results = Counter(r.status_code for r in pool.map(c.get, ["admin/users"] * remaining))
        assert results == Counter({200: remaining})
        expect(c.get("targets"), 429, "HTTP_429")
    assert monotonic() - start < 60
    asyncio.run(ping_budget(devices[3], root, blocked=True))
    expect(peer.get("targets"), 200)
    expect(admin.post("auth/logout"), 200)


def source_limit(client, db, initial):
    browser = client()
    version = browser.get("auth/session").json()["loginVersion"]
    for n in range(21):
        reply = browser.post(
            "auth/login",
            headers={"X-RC-Login": version, "X-Forwarded-For": f"192.0.2.{n + 1}"},
            json={"username": f"absent-{n}", "password": secrets.token_urlsafe(24)},
        )
        expect(reply, 401 if n < 20 else 429)
    assert db.execute("SELECT count(*) FROM audit WHERE action='login'").fetchone() == (20,)


def run(scenario, binary, dist):
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)
        (root / "known_hosts").touch(mode=0o600)
        stack.enter_context(private_environment(root))
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, database = stack.enter_context(server)
        db = stack.enter_context(closing(sqlite3.connect(database, isolation_level=None)))
        tls = ssl.create_default_context(cafile=str(cert))

        def client():
            return stack.enter_context(
                httpx.Client(base_url=url + "/api/v2/", headers={"Origin": url}, verify=tls, trust_env=False)
            )

        scenario(client, db, initial)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    print("PASS", "Rust" if binary else "Python", scenario.__name__, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for scenario in (account, issuance_conflict, budgets, source_limit):
        for executable in (None, args.binary.resolve(strict=True)):
            run(scenario, executable, args.dist)
