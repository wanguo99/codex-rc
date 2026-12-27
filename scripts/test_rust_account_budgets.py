"""P0-06 F03-040. Independent registration and recovery limits on Linux loopback."""

import argparse
from contextlib import ExitStack, closing
from pathlib import Path
import secrets
import sqlite3
import ssl
import tempfile
import time
from uuid import UUID

import httpx

from rust_cli import free_port
from rust_contract import finish, sync_response
from rust_diff import check, private_environment, start_python, start_rust
from test_rust_registration import REGISTER, SESSION, capability, denied

RECOVER = "auth/recover"
LIMIT = "请求次数过多，请稍后重试。"


def snapshot(db):
    tables = (
        "users",
        "workspaces",
        "memberships",
        "account_recovery",
        "account_tickets",
        "devices",
        "web_sessions",
        "audit",
    )
    return [db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() for table in tables]


def exercise(clients, db, expiry):
    before = snapshot(db)
    requests = set()
    password = secrets.token_urlsafe(24)

    def reject(source, route, data, status, reason=None, code=None):
        response = clients[source].post(route, json=data)
        denied(response, status, code)
        payload = response.json()
        if reason is not None:
            check(payload["detail"] == reason, (route, status, "unexpected reason"))
        request = UUID(payload["requestId"])
        check(request.version == 4 and request not in requests, "invalid request ID")
        requests.add(request)
        if "password" in data:
            check(data["password"] not in response.text, "private input returned")

    # Business denials after admission. No account is created and the
    # recovery forms have no proof and refer only to absent synthetic users.
    def register(source, limited=False):
        name = "fixture-register"
        data = dict(username=name, password=name)
        if limited:
            reject(source, REGISTER, data, 429, LIMIT)
        else:
            reject(source, REGISTER, data, 422, "新密码不能与当前密码或用户名相同。")

    def recover(source, name, limited=False):
        data = dict(username=name, password=password)
        if limited:
            reject(source, RECOVER, data, 429, LIMIT)
        else:
            reject(source, RECOVER, data, 403, "找回凭据不正确、已失效或未设置。")

    for route in (REGISTER, RECOVER):
        reject(1, route, {}, 422, code="INVALID_REQUEST")
        reject(1, route, dict(username="-invalid", password=password), 422)
    for invalid in (
        {"code": "x" * 31},
        {"answer": "x" * 19},
        {"question": "undefined"},
        {"extra": True},
    ):
        data = dict(username="fixture-a", password=password) | invalid
        reject(1, RECOVER, data, 422, code="INVALID_REQUEST")

    for _ in range(5):
        register(1)
    register(1, limited=True)
    for _ in range(5):
        recover(1, "fixture-a")

    # Each saturated dimension must leave the other one and the global
    # budget unchanged. The second source and second name still get five.
    recover(2, "  FIXTURE-A ", limited=True)
    recover(1, "fixture-b", limited=True)
    for _ in range(5):
        recover(2, "fixture-b")

    # Registration has no name limit. Its twentieth admission must not
    # block the ten remaining recoveries, including on the same sources.
    for source in (2, 3, 4):
        for _ in range(5):
            register(source)
    register(5, limited=True)
    for source in (3, 4):
        for _ in range(5):
            recover(source, f"fixture-{source}")
    recover(5, "fixture-fresh", limited=True)
    check(snapshot(db) == before, "account state changed on denial")

    if expiry:
        time.sleep(61)
        register(1)
        recover(1, "fixture-a")
        check(snapshot(db) == before, "account state changed after window")
    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")


def run(binary, dist, expiry=False):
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
            service as (_, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db,
            ExitStack() as stack,
        ):
            tls = ssl.create_default_context(cafile=str(cert))
            clients = {}
            for source in range(1, 6):
                transport = httpx.HTTPTransport(
                    verify=tls, local_address=f"127.0.0.{source}", trust_env=False
                )
                clients[source] = stack.enter_context(
                    httpx.Client(
                        base_url=f"{url}/api/v2/",
                        headers={"Origin": url},
                        transport=transport,
                        trust_env=False,
                        event_hooks={"response": [sync_response]},
                    )
                )
            capability(clients[1].get(SESSION).json(), True, False)
            exercise(clients, db, expiry)
            print(
                "PASS",
                "Rust" if binary else "Python",
                "registration 5/20, recovery 5/5/20",
                "and window expiry" if expiry else "",
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument(
        "--expiry", action="store_true", help="Wait 61 seconds per backend for window release"
    )
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        run(binary, args.dist.resolve(strict=True), args.expiry)
    finish()
