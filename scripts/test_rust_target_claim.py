"""P1-05. Claim and authenticate operator approvals without deployment hosts.

All transports terminate on disposable loopback SSH fixtures. The reference
uses in-process ASGI for manual enrollment. Direct-enrollment alias tests use
the regular isolated HTTPS runner. Omit the binary for the Python baseline.
"""

import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from codex_rc.server.config import ServerConfig, initialize_private_directory
from codex_rc.server.web import create_app
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_device_switch import closed
from test_rust_online import OnlineHost
from test_rust_target_policy import approval, connect
from test_rust_target_requests import ORIGIN, command, items, reference_login, request, service
from test_rust_visible import summary


@asynccontextmanager
async def manual(root, binary, dist, *, direct=False, pins=None):
    check(not (root / "known_hosts").exists(), "deployment host file must be absent")
    if binary:
        port = free_port()
        profile = root / "test.toml"
        settings = f"port={port}\nconfig_dir='state'\n"
        if direct:
            settings += "ssh_direct_only=true\n"
        if pins:
            file = root / "fixture-pins"
            file.write_text("".join(f"[{addr}]:{number} {key}\n" for (addr, number), key in pins.items()))
            file.chmod(0o600)
            settings += "ssh_known_hosts='fixture-pins'\n"
        profile.write_text(settings)
        profile.chmod(0o600)
        with start_rust(root, port, binary) as (_, cert, _):
            yield lambda *args: login(f"https://127.0.0.1:{port}", cert.parent, *args)
        return
    state = root / "state"
    app = create_app(
        ServerConfig(
            state / "central.sqlite3",
            initialize_private_directory(state),
            frozenset({ORIGIN}),
            state / "tls.crt",
            state / "tls.key",
            dist,
            ssh_direct_only=direct,
            ssh_user_known_hosts=Path.home() / ".ssh/known_hosts" if direct else None,
            ssh_hosts=pins or {},
        )
    )
    try:
        yield lambda *args: reference_login(app, *args)
    finally:
        await app.state.connections.close()


async def claim(actor, ident, *, status=200, **extra):
    reply = await actor.post("targets", json={"approvalId": ident, **extra})
    check(
        "x-rc-stub" not in reply.headers and reply.status_code == status,
        ("claim response", status, reply.status_code),
    )
    if status == 404:
        check(reply.json()["detail"] == "运行环境或登记记录不可用。", "uniform object denial")
    return reply.json()


async def verify_claim(owner, other, view, db, ident, disabled, binary):
    for bad in ("", "x" * 65, None, 1):
        await claim(owner, bad, status=422)
    for change in (
        {"port": 2222},
        {"address": "127.0.0.1"},
        {"socketPath": "/fixture/changed"},
        {"label": "changed"},
        {"linuxUser": "changed"},
        {"workspaceId": str(uuid4())},
    ):
        await claim(owner, ident, status=422, **change)
    await claim(owner, disabled, status=404)
    await claim(owner, str(uuid4()), status=404)
    await claim(owner, "界" * 64, status=404)
    await claim(other, ident, status=404)
    stale = await owner.post("targets", json=dict(approvalId=ident), headers={"X-RC-Device": str(uuid4())})
    check(stale.status_code == 401, "wrong device")
    with db:
        db.execute(
            "INSERT INTO socket_policy VALUES(1,?,?,?)", (str(uuid4()), '{"hosts":[],"sockets":[]}', "[]")
        )
    try:
        await claim(owner, ident, status=404)
    finally:
        with db:
            db.execute("DELETE FROM socket_policy")
    if binary:
        db.execute("""CREATE TRIGGER reject_claim BEFORE INSERT ON audit
        WHEN NEW.action='target.claim' BEGIN SELECT RAISE(ABORT,'synthetic'); END""")
        try:
            check(
                (await owner.post("targets", json=dict(approvalId=ident))).status_code >= 500,
                "audit rollback",
            )
        finally:
            db.execute("DROP TRIGGER reject_claim")
    check(not await items(owner, "targets"), "failed request created target")
    check(
        not db.execute("SELECT 1 FROM target_grants").fetchall()
        and not db.execute("SELECT 1 FROM approved_bindings WHERE target_id IS NOT NULL").fetchall(),
        "partial target grant",
    )
    replies = await asyncio.gather(*(claim(owner, ident) for _ in range(4)))
    target = replies[0]["id"]
    check(
        all(row == summary(target, "Shared", manageable=True) for row in replies), "idempotent offline claim"
    )
    check(
        db.execute("SELECT * FROM target_grants").fetchall()
        == [(view["workspace"]["id"], target, view["user"]["id"], "owner")],
        "only genuine workspace owner",
    )
    check(
        db.execute(
            "SELECT COUNT(*) FROM audit WHERE action='target.claim' AND object_id=? AND user_id=? AND outcome='success'",
            (target, view["user"]["id"]),
        ).fetchone()
        == (4,),
        "claim audit",
    )
    for change, undo in (
        ("UPDATE target_grants SET role='read'", "UPDATE target_grants SET role='owner'"),
        ("UPDATE targets SET status='disabled'", "UPDATE targets SET status='unconfigured'"),
    ):
        with db:
            db.execute(change)
        try:
            await claim(owner, ident, status=404)
        finally:
            with db:
                db.execute(undo)
    check(not db.execute("SELECT 1 FROM connection_attempts").fetchall(), "claim started verification")
    return target


async def attempt(owner, target, body, *, reconnect=False):
    base = "targets/" + target
    reply = await owner.post(base + ("/reconnect" if reconnect else "/connect"), json=body)
    check(reply.status_code == 202, ("connect without deployment record", reply.status_code))

    async def done():
        view = success(await owner.get(base + "/status"))
        return view if view["state"] != "connecting" else None

    return await eventually(done, seconds=25)


async def approved(root, binary, dist):
    password, temp, other_password = (secrets.token_urlsafe(24) for _ in range(3))
    async with service(root, binary, dist) as (initial, path, authenticate), authenticate(initial) as owner:
        view = await rotate(owner, initial, password)
        success(await owner.post(USERS, json=dict(username="other", password=temp)))
        async with authenticate(temp, "other") as other:
            await rotate(other, temp, other_password)
    if not binary:
        command(None, path, "init-vault")
    async with OnlineHost(root / "known").listen() as host, OnlineHost(root / "changed").listen() as changed:
        host.expected_path = "/fixture/approved"
        changed.expected_path = "/fixture/replaced"
        public = root / "public"
        public.write_bytes(host.key.export_public_key())
        public.chmod(0o600)
        ident = approval(path, binary, host.port, host.expected_path, login=host.login)
        different = approval(path, binary, changed.port, changed.expected_path, login=changed.login)
        disabled = approval(path, binary, host.port, "/fixture/revoked", login=host.login)
        command(binary, path, "revoke-target", disabled)
        async with (
            manual(root, binary, dist) as authenticate,
            authenticate(password) as owner,
            authenticate(other_password, "other") as other,
        ):
            policy = success(await owner.get("enrollment-policy"))
            check(
                not policy["directOnly"] and not policy["selfService"] and policy["canRememberPassword"],
                "manual policy",
            )
            # An operator pin belongs to this approval. It cannot be used as
            # a deployment host source by either Web account.
            for actor in (owner, other):
                denied = await actor.post(ENROLL, json=host.enrollment(False))
                check(denied.status_code == 403 and not host.auth, "operator pin granted enrollment")
                denied = await actor.post(
                    "ssh-host-check", json=dict(address="127.0.0.1", port=host.port, linuxUser=host.login)
                )
                check(denied.status_code == 403, "operator pin escaped into host lookup")
            exact = await request(
                owner,
                address="127.0.0.1",
                port=host.port,
                linuxUser=host.login,
                socketPath=host.expected_path,
            )
            check(exact == dict(requestId=None, approvalId=ident), "approved lookup")
            with connect(path) as db:
                current = success(await owner.get("auth/session"))
                check(current["user"]["id"] == view["user"]["id"], "owner scope")
                target = await verify_claim(owner, other, current, db, ident, disabled, binary)
                check(not host.auth and not host.paths, "claim implies no authentication")
                wrong = (await claim(owner, different))["id"]
                refused = await attempt(owner, wrong, changed.enrollment(False)["credential"])
                check(
                    refused["errorCode"] == "ssh_host_identity" and not changed.auth and not changed.paths,
                    ("host pin before authentication", refused.get("errorCode")),
                )
                denied = await other.post(
                    f"targets/{target}/connect", json=host.enrollment(False)["credential"]
                )
                check(denied.status_code == 404 and not host.auth, "foreign connect")
                live = await attempt(owner, target, host.enrollment(True)["credential"])
                check(
                    live["state"] == "online" and live["binding"]["socketPath"] == host.expected_path,
                    "manual connection",
                )
                check((await claim(owner, ident))["connectionState"] == "online", "online duplicate status")
                check(len(host.auth) == 1 and host.paths == [host.expected_path], "no duplicate SSH")
                success(
                    await owner.post(
                        f"targets/{target}/disconnect", json=dict(connectionEpoch=live["connectionEpoch"])
                    )
                )
                await closed(host)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "target foreign keys")
        async with manual(root, binary, dist) as authenticate, authenticate(password) as owner:
            status = success(await owner.get(f"targets/{target}/status"))
            check(
                status["manuallyDisconnected"] and len(host.auth) == 1,
                "stored password restored without consent",
            )
            live = await attempt(owner, target, dict(operationId=str(uuid4())), reconnect=True)
            check(
                live["state"] == "online" and len(host.auth) == 2 and host.paths == [host.expected_path] * 2,
                "approved credential reconnect after restart",
            )
            success(
                await owner.post(
                    f"targets/{target}/disconnect", json=dict(connectionEpoch=live["connectionEpoch"])
                )
            )
            await closed(host)
        # The stock direct-only UI hides claims, but H046 is still bound
        # to ownership and remains callable. It never confers host trust.
        direct_id = approval(path, binary, host.port, "/fixture/direct", login=host.login)
        endpoint = ("127.0.0.1", host.port)
        pins = {endpoint: host.key.export_public_key().decode().strip()}
        async with (
            manual(root, binary, dist, direct=True, pins=pins) as authenticate,
            authenticate(password) as owner,
        ):
            check(success(await owner.get("enrollment-policy"))["directOnly"], "direct policy")
            fresh = await claim(owner, direct_id)
            check(
                fresh["connectionState"] == "offline" and len(host.auth) == 2, "direct approval did not dial"
            )
        conflict = {endpoint: changed.key.export_public_key().decode().strip()}
        modes = [(True, None), (True, conflict)]
        if binary:
            # Rust additionally preserves deployment pins in manual mode.
            modes.append((False, conflict))
        for direct, pins in modes:
            async with (
                manual(root, binary, dist, direct=direct, pins=pins) as authenticate,
                authenticate(password) as owner,
            ):
                check((await claim(owner, direct_id))["id"] == fresh["id"], "repeat with no host access")
                for op, body in [
                    ("connect", host.enrollment(False)["credential"]),
                    ("reconnect", {"operationId": str(uuid4())}),
                ]:
                    denied = await owner.post(f"targets/{target}/{op}", json=body)
                    check(
                        denied.status_code == 409 and "主机信任配置已变化" in denied.json()["detail"],
                        ("missing or conflicting deployment pin", op, denied.status_code),
                    )
                check(
                    len(host.auth) == 2 and len(host.paths) == 2,
                    "deployment pins must not fall back to the saved approval",
                )
        command(binary, path, "revoke-target", ident)
        async with manual(root, binary, dist) as authenticate, authenticate(password) as owner:
            await claim(owner, ident, status=404)
            check(len(host.auth) == 2, "revoked password restored")
        check(
            not host.unexpected and not host.responses and not host.calls("thread/resume"),
            "native side effect",
        )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "manual claims, operator pins and authenticated reconnect",
        flush=True,
    )


async def aliases(root, binary, dist):
    first, alias = OnlineHost(root / "one"), OnlineHost(root / "alias")
    alias.key = first.key
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with first.listen(), alias.listen():
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (first, alias)))
        pins.chmod(0o600)
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), connect(path) as db:
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                temp = secrets.token_urlsafe(24)
                success(await owner.post(USERS, json=dict(username="other", password=temp)))
                async with login(url, cert.parent, temp, "other") as other:
                    await rotate(other, temp, secrets.token_urlsafe(24))
                    original = success(await owner.post(ENROLL, json=first.enrollment(False)))
                    for actor, host in ((owner, first), (owner, alias), (other, alias)):
                        reply = await actor.post(ENROLL, json=host.enrollment(False))
                        check(
                            reply.status_code == 409 and not alias.auth and len(first.auth) == 1,
                            "implicit duplicate or alias",
                        )
                    separate = success(await other.post(ENROLL, json=first.enrollment(False)))
                    check(
                        original["targetId"] != separate["targetId"] and len(first.auth) == 2,
                        "independent exact ordinary login",
                    )
                    check(
                        db.execute("SELECT count(DISTINCT user_id) FROM approved_bindings").fetchone()
                        == (2,),
                        "two explicit authorizations",
                    )
                    for actor, entry in ((owner, original), (other, separate)):
                        success(
                            await actor.post(
                                f"targets/{entry['targetId']}/disconnect",
                                json=dict(connectionEpoch=entry["connectionEpoch"]),
                            )
                        )
                    await closed(first)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "duplicate and same-key alias denied, independent exact login",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for case in approved, aliases:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(case(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
