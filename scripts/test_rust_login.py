"""P0-04B. Login discovery, Unicode normalization and transactional cleanup."""

import argparse
from contextlib import ExitStack, closing
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
import tempfile
from time import time
from uuid import uuid4

import httpx

from codex_rc.passwords import initial_password_hash
from rust_cli import free_port
from rust_diff import check, private_environment, start_python, start_rust
from test_rust_auth import change, expect, login, refresh, sessions


def submit(client, name, password, **extra):
    version = expect(client.get("auth/session"), 200).json()["loginVersion"]
    return client.post(
        "auth/login",
        headers={"X-RC-Login": version},
        json={"username": name, "password": password, **extra},
    )


def cleanup(client, db, initial):
    admin = client()
    login(admin, initial)
    new = secrets.token_urlsafe(24)
    expect(change(admin, initial, new), 200)
    current = refresh(admin)
    owner = admin.get("auth/session").json()["user"]["id"]
    expect(
        admin.post("admin/users", json={"username": "peer-user", "password": secrets.token_urlsafe(24)}), 201
    )
    peer = db.execute("SELECT id FROM users WHERE username='peer-user'").fetchone()[0]
    now = time()
    day = 86400

    def seed(user, device_age, browser_age, *, active=False):
        device = str(uuid4())
        db.execute(
            "INSERT INTO devices(id,user_id,created_at) VALUES (?,?,?)",
            (device, user, now - device_age * day),
        )
        db.execute(
            "INSERT INTO web_sessions VALUES (?,?,?,?,?)",
            (str(uuid4()), user, device, now - device_age * day, now + (3600 if active else -60)),
        )
        db.execute(
            "INSERT INTO browser_logins VALUES (?,?,?,?)",
            (str(uuid4()), device, str(uuid4()), now - browser_age * day),
        )
        return device

    active = {seed(owner, 400, 400, active=True) for _ in range(33)} | {current}
    old = seed(owner, 31, 367)
    db.execute("INSERT INTO central_push_subscriptions VALUES (?,?,?,?)", (old, owner, str(uuid4()), "{}"))
    recent = seed(owner, 29, 365)
    past_device = seed(owner, 40, 365)
    foreign = seed(peer, 400, 400)

    def rows(table, key):
        return {v for (v,) in db.execute(f"SELECT {key} FROM {table}")}

    def snapshot():
        return (
            sessions(db),
            rows("devices", "id"),
            rows("browser_logins", "device_id"),
            rows("central_push_subscriptions", "device_id"),
        )

    before = snapshot()
    db.execute("""CREATE TRIGGER cleanup_error BEFORE DELETE ON devices
        BEGIN SELECT RAISE(ABORT, 'fixture cleanup'); END""")
    applicant = client()
    failed = expect(submit(applicant, "admin", new), 503, "HTTP_503")
    check("set-cookie" not in failed.headers and snapshot() == before, "issuer cleanup rollback")
    db.execute("DROP TRIGGER cleanup_error")
    fresh = login(applicant, new)
    after, devices, browsers, push = snapshot()
    check(set(after) == active | {fresh}, "expired sessions")
    check(devices == before[1] - {old, past_device} | {fresh}, "device cleanup scope")
    check(browsers == before[2] - {old, foreign} | {fresh}, "browser retention")
    check(recent in browsers and foreign in devices and not push, "active or foreign device displaced")
    check(refresh(admin) == current, "other active browser displaced")


def usernames(client, db, initial):
    owner, candidate = client(), client()
    login(owner, initial)
    expect(change(owner, initial, secrets.token_urlsafe(24)), 200)
    refresh(owner)
    secret = "🧪" * 256
    expect(owner.post("admin/users", json={"username": "kilo", "password": secret}), 201)
    for name, value in [("", secret), ("a" * 41, secret), ("kilo", ""), ("kilo", secret + "x")]:
        expect(submit(candidate, name, value), 422, "INVALID_REQUEST")
    for name, value in [(" ", "wrong"), ("kilo", "x"), ("missing", "x"), ("x" * 40, "x")]:
        result = expect(submit(candidate, name, value), 401, "HTTP_401")
        check(result.json()["detail"] == "用户名或密码不正确。", "different rejection detail")
    db.execute("UPDATE users SET enabled=0 WHERE username='kilo'")
    expect(submit(candidate, "kilo", secret), 401, "HTTP_401")
    db.execute("UPDATE users SET enabled=1 WHERE username='kilo'")
    expect(submit(candidate, "\x1f KILO ".ljust(40), secret), 200)
    check(candidate.get("auth/session").json()["user"]["username"] == "kilo", "normalization")
    check(
        db.execute("SELECT count(*) FROM audit WHERE action='login' AND outcome='rejected'").fetchone()
        == (5,),
        "invalid requests must not reach password verification",
    )


def policy(client, db, initial, days, url, *, rust):
    browser = client()
    cap = expect(browser.get("auth/session?capabilities=browser-login"), 200)
    check(cap.json() == {"authenticated": False, "sharedLogin": True} and not cap.cookies, "capabilities")
    view = expect(browser.get("auth/session"), 200).json()
    check(view.pop("rememberDays", 30) == days and len(view.pop("loginVersion")) == 64, "policy")
    check(view.pop("accountRecovery", False) is (not rust), "recovery capability")
    check(view == {"authenticated": False, "accountTickets": True, "sharedLogin": True}, "unexpected policy")
    subprocess.run(
        ["node", Path(__file__).with_name("rust_login_browser.mjs"), url, str(days)], check=True, timeout=45
    )
    response = expect(submit(browser, "admin", initial, remember=True), 200)
    device = refresh(browser)
    issued, expires, _ = sessions(db)[device]
    check(abs(expires - issued - (days * 86400 or 28800)) < 2, "remember window")
    check(
        all(("Max-Age=" in s) == bool(days) for s in response.headers.get_list("set-cookie")), "cookie window"
    )


def bootstrap(client, db, external):
    # The explicit init-admin default is limited to the physical trusted listener.
    db.execute(
        "UPDATE users SET password_hash=? WHERE username='admin'", (initial_password_hash("admin", "admin"),)
    )
    actor = client()
    actor.headers["X-Forwarded-For"] = "127.0.0.1"
    reply = submit(actor, "admin", "admin")
    if external:
        expect(reply, 403, "HTTP_403")
        check(not sessions(db), "bootstrap outside trusted origin")
    else:
        expect(reply, 200)
        refresh(actor)
        expect(change(actor, "admin", secrets.token_urlsafe(24)), 200)


def listener_change(binary, dist):
    # A session established on loopback before an external origin is declared
    # must still honor the running listener's policy at password-change time.
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        root = Path(tmp)
        port = free_port()
        url = f"https://127.0.0.1:{port}"

        def service(external):
            if not binary:
                return start_python(root, port, dist, external_origin=external)
            origins = [url] + (["https://outside.example.invalid"] if external else [])
            path = root / "test.toml"
            path.write_text(f"port={port}\nconfig_dir='state'\norigins={origins}\n")
            path.chmod(0o600)
            return start_rust(root, port, binary)

        with service(False) as (_, cert, path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(
                    "UPDATE users SET password_hash=? WHERE username='admin'",
                    (initial_password_hash("admin", "admin"),),
                )
            tls = ssl.create_default_context(cafile=str(cert))
            with httpx.Client(
                base_url=url + "/api/v2/", headers={"Origin": url}, verify=tls, trust_env=False
            ) as c:
                device = login(c, "admin")
                cookies = httpx.Cookies(c.cookies)
        new = secrets.token_urlsafe(24)
        for external in (True, False):
            with service(external) as (initial, _, _):
                check(not initial, "credential reissued on restart")
                with httpx.Client(
                    base_url=url + "/api/v2/",
                    headers={"Origin": url, "X-RC-Device": device},
                    cookies=cookies,
                    verify=tls,
                    trust_env=False,
                ) as c:
                    check(
                        expect(c.get("auth/session"), 200).json()["mustChangePassword"],
                        "lost bootstrap session",
                    )
                    response = change(c, "admin", new)
                    if external:
                        expect(response, 403, "HTTP_403")
                        check("set-cookie" not in response.headers, "unexpected new login")
                    else:
                        expect(response, 200)
    print("PASS", "Rust" if binary else "Python", "bootstrap listener change", flush=True)


def exercise(binary, dist, scenario, days=30, external=False):
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)
        stack.enter_context(private_environment(root))
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        if binary:
            origins = [url] + (["https://outside.example.invalid"] if external else [])
            profile = root / "test.toml"
            profile.write_text(f"port={port}\nconfig_dir='state'\nremember_days={days}\norigins={origins}\n")
            profile.chmod(0o600)
            server = start_rust(root, port, binary)
        else:
            server = start_python(root, port, dist, remember_days=days, external_origin=external)
        initial, cert, path = stack.enter_context(server)
        tls = ssl.create_default_context(cafile=str(cert))
        db = stack.enter_context(closing(sqlite3.connect(path, isolation_level=None)))

        def client():
            return stack.enter_context(
                httpx.Client(base_url=url + "/api/v2/", headers={"Origin": url}, verify=tls, trust_env=False)
            )

        if scenario is bootstrap:
            bootstrap(client, db, external)
        elif scenario is policy:
            policy(client, db, initial, days, url, rust=binary is not None)
        else:
            scenario(client, db, initial)
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", scenario.__name__, days, external, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for scenario in (cleanup, usernames, policy, bootstrap):
        for binary in (None, args.binary.resolve(strict=True)):
            if scenario is policy:
                for days in (0, 7, 30):
                    exercise(binary, args.dist, scenario, days)
            elif scenario is bootstrap:
                for external in (False, True):
                    exercise(binary, args.dist, scenario, external=external)
                listener_change(binary, args.dist)
            else:
                exercise(binary, args.dist, scenario)
