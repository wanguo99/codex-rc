"""P1-03. Synthetic SSH and native catalog handshake, then rotate a fixture pin."""

import asyncio
from contextlib import closing
import secrets
import sqlite3
from uuid import uuid4

from rust_cli import free_port
from rust_diff import check, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_device_switch import closed
from test_rust_online import OnlineHost

TABLES = ("targets", "approved_bindings", "target_grants", "target_passwords", "connection_attempts")


def no_target(db):
    for table in TABLES:
        check(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "unpublished " + table)


async def verify(owner, host, db, *, fail):
    host.block = "thread/list"
    body = host.enrollment(True)
    task = asyncio.create_task(owner.post(ENROLL, json=body))
    try:
        await host.wait(1)
        check(not task.done() and len(host.channels) == 1, "one verifying SSH connection")
        no_target(db)
        check(not success(await owner.get("targets"))["items"], "no premature target")
        params = host.calls("thread/list")[-1]
        check(
            params["limit"] == 1
            and params.get("useStateDbOnly")
            and params.get("currentAccountOnly")
            and params.get("archived") is False,
            "lightweight current-account catalog",
        )
        host.block = None
        await host.release(fail=fail)
        result = await task
        check(host.private not in result.text, "raw upstream failure")
        return result
    finally:
        host.block = None
        host.held.clear()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def enrollment(owner, host, path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        view = success(await owner.get("auth/session"))
        # Simulate proposals from before this deployment switched to direct-only.
        with db:
            for socket_path in (host.expected_path, "/fixture/keep"):
                db.execute(
                    "INSERT INTO environment_requests VALUES(?,?,?,?,?,?,?,?,0)",
                    (
                        str(uuid4()),
                        view["workspace"]["id"],
                        view["user"]["id"],
                        "Pending",
                        "127.0.0.1",
                        host.port,
                        host.login,
                        socket_path,
                    ),
                )

        def pending():
            return {row[0] for row in db.execute("SELECT socket_path FROM environment_requests")}

        invalid = host.enrollment(True)
        invalid["credential"]["password"] = secrets.token_urlsafe(24)
        check((await owner.post(ENROLL, json=invalid)).status_code == 409, "invalid synthetic credential")
        await closed(host)
        check(not host.frames and not host.paths, "no channel before authentication")
        no_target(db)
        denied = await verify(owner, host, db, fail=True)
        check(
            denied.status_code == 409
            and denied.json()["detail"] == "目标 Codex 未接受会话目录查询，请检查 CLI 版本。",
            "catalog rejection",
        )
        await closed(host)
        no_target(db)
        db.execute("""CREATE TRIGGER fail_publication BEFORE INSERT ON target_passwords
                   BEGIN SELECT abs(-9223372036854775808); END""")
        try:
            result = await verify(owner, host, db, fail=False)
            check(result.status_code >= 400, "saved credential transaction failure")
        finally:
            db.execute("DROP TRIGGER fail_publication")
        await closed(host)
        no_target(db)
        check(pending() == {host.expected_path, "/fixture/keep"}, "failed publication retained requests")
        before = len(host.auth)
        link = success(await verify(owner, host, db, fail=False))
        check(link["state"] == "online" and link["catalogEmpty"] is False, "verified catalog")
        check(pending() == {"/fixture/keep"}, "only matched request removed")
        target = link["targetId"]
        for table in TABLES:
            check(db.execute(f"SELECT count(*) FROM {table}").fetchone() == (1,), "one atomic " + table)
        info = success(await owner.get(f"targets/{target}/status"))
        check(
            info["connectionEpoch"] == link["connectionEpoch"]
            and len(host.auth) == before + 1
            and len(host.channels) == 1,
            "reuse verified connection",
        )
        success(
            await owner.post(
                f"targets/{target}/disconnect", json={"connectionEpoch": link["connectionEpoch"]}
            )
        )
        await closed(host)
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "publication foreign keys")
        return target


async def publication(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)

    def server():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with OnlineHost(root).listen() as host:
        with server() as (initial, cert, path):
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, password)
                target = await enrollment(owner, host, path)
        host.write_pin(False)
        before = (len(host.auth), len(host.paths), len(host.frames))
        with server() as (_, cert, _):
            async with login(url, cert.parent, password) as owner:
                for route, body in (
                    ("connect", host.enrollment(False)["credential"]),
                    ("reconnect", dict(operationId=str(uuid4()))),
                ):
                    result = await owner.post(f"targets/{target}/{route}", json=body)
                    check(
                        result.status_code == 409 and "x-rc-stub" not in result.headers,
                        ("changed pin", route, result.status_code),
                    )
        check(
            (len(host.auth), len(host.paths), len(host.frames)) == before,
            "changed pin attempted authentication",
        )
        check(
            not host.unexpected and not host.responses and not host.calls("thread/resume"),
            "no native task or resume",
        )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "isolated publication rollback, authenticated channel reuse and changed pins",
        flush=True,
    )
