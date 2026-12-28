"""P1-06 F05-043/046. Exercise Linux enrollment with disposable loopback SSH fixtures."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import asyncssh
from fastapi import HTTPException

from codex_rc.server import first_use_ssh, runtime
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SOCKET, login, success
from rust_target_publish import no_target, verify
from test_rust_accounts import USERS, rotate
from test_rust_device_switch import closed, expire
from test_rust_online import OnlineHost
from test_rust_target_requests import command


PENDING = "此 SSH 连接正在验证，请等待本次验证完成。"
USER = "当前账号的新增连接"
HOST = "此 SSH 主机的"
SERVICE = "服务器的新增连接"


async def expired_confirmation(root):
    # The Python enrollment route calls confirm() before constructing its SSH binding.
    path = root / "temporary-pins"
    policy = first_use_ssh.FirstUseSSH(path, ("10.0.0.0/24",))
    owner = SimpleNamespace(user_id="user", workspace_id="workspace", device_id="device")
    endpoint = ("10.0.0.2", 22)
    key = asyncssh.generate_private_key("ssh-ed25519").convert_to_public()
    with (
        patch.object(policy, "permits", return_value=True),
        patch.object(asyncssh, "get_server_host_key", return_value=key),
        patch.object(first_use_ssh, "monotonic", return_value=500) as clock,
    ):
        result = await policy.discover(owner, endpoint, "fixture", set())
        clock.return_value += 120
        try:
            policy.confirm(owner, endpoint, "fixture", result["confirmationId"], None)
        except HTTPException as error:
            check(error.status_code == 409 and not policy.pins and not path.exists(), "expired Linux pin")
        else:
            raise AssertionError("expired confirmation was accepted")
    print("PASS Python rejected expired Linux authorization at 120s before binding", flush=True)


async def clock_reference():
    """Drive the real Python admission path up to transport creation, without dialing."""

    class Admitted(Exception):
        pass

    registry = SimpleNamespace(
        check_enrollment=lambda owner, b: b.slot,
        canonical_key=lambda b: b.host,
        transport_binding=lambda b: b,
    )
    pool = runtime.TargetConnections(registry)

    async def attempt(user, host, refusal=None, *, slot=None):
        owner = SimpleNamespace(user_id=str(user), workspace_id="fixture")
        binding = SimpleNamespace(host=str(host), socket_path=SOCKET, slot=slot)
        before = list(pool.enrollment_attempts)
        try:
            await pool.enroll(owner, binding, "fixture", None, str(uuid4()))
        except Admitted:
            check(refusal is None and not pool.enrolling, "released on transport failure")
        except runtime.ConnectionLimit as exc:
            check(str(exc) == refusal and pool.enrollment_attempts == before, "exact admission refusal")
        else:
            raise AssertionError("unexpected publication")

    with (
        patch.object(runtime, "monotonic", return_value=500) as clock,
        patch.object(pool, "_new_session", side_effect=Admitted) as transport,
    ):
        pool.enrolling[("inventory", "shared")] = ("first", asyncio.current_task())
        await attempt("other", "alias", PENDING, slot="shared")
        pool.enrolling.clear()
        for i in range(120):
            await attempt(i // 4, i // 12)
            if i == 3:
                await attempt(0, 20, f"{USER}验证次数达到上限，请 300 秒后重试。")
            if i == 11:
                await attempt(40, 0, f"{HOST}验证次数达到上限，请 300 秒后重试。")
        clock.return_value += 299.5
        await attempt(40, 20, f"{SERVICE}验证次数达到上限，请 1 秒后重试。")
        check(transport.call_count == len(pool.enrollment_attempts) == 120, "120 accepted attempts")
        clock.return_value += 0.5
        await attempt(0, 0)
        check(pool.enrollment_attempts == [(800, "0", "0")] and transport.call_count == 121, "window reset")
        # Stagger the owner and host windows. The later deadline must win
        # when both apply, then one slot becomes available at a time.
        for i in range(1, 4):
            clock.return_value = 800 + i
            await attempt(0, 0)
        for i in range(12):
            clock.return_value = 900 + i
            await attempt(1 + i // 4, 1)
        clock.return_value = 1099.5
        await attempt(0, 1, f"{HOST}验证次数达到上限，请 101 秒后重试。")
        clock.return_value = 1100
        await attempt(0, 0)
        await attempt(0, 0, f"{USER}验证次数达到上限，请 1 秒后重试。")
        clock.return_value = 1200
        await attempt(4, 1)
        await attempt(4, 1, f"{HOST}验证次数达到上限，请 1 秒后重试。")
        clock.return_value = 1201
        await attempt(4, 1)
    print("PASS Python injected clock, shared inventory reservation and 4/12/120 budgets at 299.5/300s")


async def preflight(owner, expired, host, db):
    attempts = []

    def record(_, writer):
        attempts.append(True)
        writer.close()

    async with await asyncio.start_server(record, "127.0.0.1", 0) as untrusted:
        port = untrusted.sockets[0].getsockname()[1]
        for change, code in (
            (dict(port=port), 403),
            (dict(port=port, confirmationId=str(uuid4())), 403),
            (dict(socketPath="/fixture/alternate.sock"), 422),
            (dict(credential=dict(operationId=str(uuid4()), method="agent")), 422),
        ):
            result = await owner.post(ENROLL, json=host.enrollment(False) | change)
            check(result.status_code == code, ("preflight rejection", code, result.status_code))
        expire(db, expired)
        result = await expired.post(ENROLL, json=host.enrollment(False))
        check(result.status_code == 401 and not attempts and not host.auth, "no unauthorized verification")
    no_target(db)


async def reject_catalog(owner, host, db):
    reply = await verify(owner, host, db, fail=True)
    check(
        reply.status_code == 409
        and reply.json()["detail"] == "目标 Codex 未接受会话目录查询，请检查 CLI 版本。",
        ("failed catalog", reply.status_code),
    )
    await closed(host)
    no_target(db)


async def pending(owner, peer, other, first, alias, db):
    first.block = "thread/list"
    task = asyncio.create_task(owner.post(ENROLL, json=first.enrollment(False)))
    try:
        await first.wait(1)
        for host in first, alias:
            reply = await peer.post(ENROLL, json=host.enrollment(False), timeout=2)
            check(
                reply.status_code == 429
                and reply.json()["code"] == "HTTP_429"
                and reply.json()["detail"] == PENDING,
                ("duplicate physical login", reply.status_code),
            )
        check(len(first.auth) == 1 and not alias.auth, "duplicate before authentication")
        # Another user may verify the same ordinary Linux login while this one is pending.
        await reject_catalog(other, alias, db)
        check(not task.done() and not success(await peer.get("targets"))["items"], "still unpublished")
    finally:
        first.block = None
        if first.held:
            await first.release(fail=True)
        result = await task
    check(result.status_code == 409 and first.private not in result.text, "first catalog rejection")
    await closed(first)
    no_target(db)


async def limited(actor, host, label):
    before = len(host.auth)
    reply = await actor.post(ENROLL, json=host.enrollment(False))
    check(reply.status_code == 429 and reply.json()["code"] == "HTTP_429", ("rate limit", reply.status_code))
    wait = re.fullmatch(label + r"验证次数达到上限，请 ([0-9]+) 秒后重试。", reply.json()["detail"])
    check(wait and 1 <= int(wait[1]) <= 300 and len(host.auth) == before, "no authentication during limit")


async def publish(actor, host, observer, *, private_key):
    body = host.enrollment(False)
    if private_key:
        body["credential"] = dict(
            operationId=str(uuid4()),
            method="private_key",
            privateKey=host.client.export_private_key().decode(),
        )
    result = await actor.post(ENROLL, json=body)
    link = success(result)
    check(
        result.status_code == 201
        and link["state"] == "online"
        and link["connectionEpoch"]
        and not link["catalogEmpty"]
        and host.paths == [SOCKET]
        and host.auth
        and set(host.auth) == {(host.login, "key" if private_key else "password")},
        "Linux direct authentication and fixed socket",
    )
    path = f"targets/{link['targetId']}"
    check((await observer.get(path + "/status")).status_code == 404, "owner only")
    success(await actor.post(path + "/disconnect", json=dict(connectionEpoch=link["connectionEpoch"])))
    await closed(host)


async def inventory(root, binary, dist):
    # The two endpoint aliases use distinct keys. Only the inventory links them.
    first, alias, changed = [OnlineHost(root / name) for name in ("first", "alias", "changed")]
    pins = root / "known_hosts"
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    temporary = secrets.token_urlsafe(24)

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with first.listen(), alias.listen(), changed.listen():

        def write_pins():
            pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in (first, alias, changed)))
            pins.chmod(0o600)

        write_pins()
        with service() as (initial, cert, path):
            async with login(url, cert.parent, initial) as owner:
                view = await rotate(owner, initial, password)
                success(await owner.post(USERS, json=dict(username="other", password=temporary)))
        manifest = root / "owners.toml"
        manifest.write_text(f"""[[hosts]]
id="machine"
endpoints=["[127.0.0.1]:{first.port}", "[127.0.0.1]:{alias.port}", "[127.0.0.1]:{changed.port}"]
[[sockets]]
id="control"
host="machine"
user_id="{view["user"]["id"]}"
workspace_id="{view["workspace"]["id"]}"
linux_user="{first.login}"
paths=["{SOCKET}"]
""")
        manifest.chmod(0o600)
        command(binary, path, "activate-socket-owners", "--inventory", manifest, "--known-hosts", pins)
        changed.write_pin(False)
        write_pins()
        with (
            service() as (_, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        ):
            async with (
                login(url, cert.parent, password) as owner,
                login(url, cert.parent, temporary, "other") as other,
            ):
                await rotate(other, temporary, secrets.token_urlsafe(24))
                for actor, host in ((owner, changed), (other, first)):
                    result = await actor.post(ENROLL, json=host.enrollment(False))
                    check(
                        result.status_code == 409
                        and result.json()["detail"] == "此环境已登记或不可用，请在环境列表核对。"
                        and not host.auth,
                        "inventory owner and deployment key required before SSH",
                    )
                first.block = "thread/list"
                task = asyncio.create_task(owner.post(ENROLL, json=first.enrollment(False)))
                try:
                    await first.wait(1)
                    result = await owner.post(ENROLL, json=alias.enrollment(False), timeout=2)
                    check(
                        result.status_code == 429 and result.json()["detail"] == PENDING and not alias.auth,
                        "one pending reservation per inventory socket",
                    )
                finally:
                    first.block = None
                    if first.held:
                        await first.release(fail=True)
                    result = await task
                check(result.status_code == 409, "failed inventory validation")
                await closed(first)
                no_target(db)
                check(not db.execute("SELECT 1 FROM socket_claims").fetchone(), "no claim on failure")
                await publish(owner, alias, other, private_key=False)
                check(
                    db.execute("""SELECT c.socket_id, b.port FROM socket_claims c JOIN approved_bindings b
                ON c.binding_id=b.id WHERE b.target_id IS NOT NULL""").fetchall()
                    == [("control", alias.port)],
                    "verified alternate endpoint claimed once",
                )
                duplicate = await owner.post(ENROLL, json=first.enrollment(False))
                check(
                    duplicate.status_code == 409 and len(first.auth) == 1, "no second enrollment after claim"
                )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "independent socket ownership and endpoint aliases",
        flush=True,
    )


async def exercise(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    hosts = [OnlineHost(root / name) for name in ("first", "alias", "password", "key", "changed")]
    first, alias, password_host, key_host, changed = hosts
    alias.key = first.key
    async with AsyncExitStack() as stack:
        for host in hosts:
            await stack.enter_async_context(host.listen())
        changed.write_pin(False)
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, path = stack.enter_context(service)
        db = stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)))
        owner = await stack.enter_async_context(login(url, cert.parent, initial))
        password = secrets.token_urlsafe(24)
        await rotate(owner, initial, password)
        async with login(url, cert.parent, password) as expired:
            await preflight(owner, expired, first, db)
        peer = await stack.enter_async_context(login(url, cert.parent, password))
        actors = [owner]
        for user in "second", "third", "fourth":
            temporary = secrets.token_urlsafe(24)
            success(await owner.post(USERS, json=dict(username=user, password=temporary)))
            actor = await stack.enter_async_context(login(url, cert.parent, temporary, user))
            await rotate(actor, temporary, secrets.token_urlsafe(24))
            actors.append(actor)
        await pending(owner, peer, actors[1], first, alias, db)
        for i, actor in enumerate(actors[:3]):
            for j in range(1 if i < 2 else 0, 4):
                await reject_catalog(actor, first if j % 2 else alias, db)
            await limited(peer if i == 0 else actor, password_host, USER)
        check(len(first.auth) + len(alias.auth) == 12, "shared 12-attempt host budget")
        for host in first, alias:
            await limited(actors[3], host, HOST)
        no_target(db)
        result = await actors[3].post(ENROLL, json=changed.enrollment(False))
        check(
            result.status_code == 409
            and result.json()["detail"] == "SSH 主机指纹不匹配，请核对可信主机配置。"
            and not changed.auth
            and not changed.paths,
            "stale deployment key refused before credentials",
        )
        no_target(db)
        await publish(actors[3], password_host, owner, private_key=False)
        await publish(actors[3], key_host, owner, private_key=True)
        for table, count in (("targets", 2), ("target_credentials", 0), ("target_passwords", 0)):
            check(db.execute(f"SELECT count(*) FROM {table}").fetchone() == (count,), table)
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "valid references")
        check(not any(h.unexpected or h.responses for h in hosts), "no native writes")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Linux enrollment, reservation across devices and aliases, 4/12 limits and one-use credentials",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(expired_confirmation(Path(tmp)))
        asyncio.run(clock_reference())
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for case in inventory, exercise:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(case(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
