"""F05-037/040/042/063. Test key discovery, confirmation and trust reload on synthetic SSH hosts."""

import argparse
import asyncio
from contextlib import closing
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID, uuid4

from test_rust_windows_fixture import WORK, run, service

CONFIRM = os.getenv("RC_FIXTURE_CONFIRM") == "1"
RELOAD = os.getenv("RC_FIXTURE_RELOAD") == "1"
CHECK = "ssh-host-check"
ENROLL = {"linux": "enroll-ssh", "windows": "enroll-windows-ssh"}
LOGIN = "Worker"


async def endpoint():
    import asyncssh

    async with asyncio.timeout(10):
        while not (WORK / "address").exists():
            await asyncio.sleep(0.025)
    address = IPv4Address((WORK / "address").read_text())
    assert address.is_private and not address.is_loopback
    key = asyncssh.generate_private_key("ssh-ed25519")
    events = WORK / "actions"
    events.touch()
    (WORK / "secret").touch(mode=0o600)

    def report(event):
        with events.open("a") as log:
            log.write(event + "\n")

    if CONFIRM:
        return await confirming_endpoint(str(address), key, report)
    if RELOAD:
        return await reload_endpoint(str(address), key, report)

    class KeyOnly(asyncssh.SSHServer):
        def connection_made(self, conn):
            report("exchange")

        def begin_auth(self, username):
            report("unexpected-auth")
            return True

        def connection_lost(self, exc):
            report("closed")

    async with await asyncssh.create_server(
        KeyOnly, str(address), 22, server_host_keys=[key], config=None, server_version="fixture"
    ):
        (WORK / "ready").write_text(key.get_fingerprint())
        async with asyncio.timeout(90):
            while not (WORK / "done").exists():
                await asyncio.sleep(0.05)


async def compare():
    from rust_cli import free_port
    from rust_contract import checked, finish
    from rust_diff import check, private_environment
    from rust_fixture import login, success
    from test_rust_accounts import rotate

    if CONFIRM:
        return await confirm()
    if RELOAD:
        return await reload_pins()
    address = str(IPv4Address((WORK / "address").read_text()))
    fingerprint = (WORK / "ready").read_text()
    expected = []
    for rust in (False, True):
        checked.clear()
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            async with service(Path(tmp), port, rust, first_use=address + "/32") as (initial, cert, db):
                async with login(url, cert.parent, initial) as owner:
                    await rotate(owner, initial, secrets.token_urlsafe(24))
                    body = {"address": address, "port": 22, "linuxUser": "worker"}
                    response = await owner.post("ssh-host-check", json=body, timeout=8)
                    info = success(response)
                    check(
                        info["sshPlatform"] == "linux" and info["fingerprint"] == fingerprint,
                        "first-use fingerprint",
                    )
                    check(
                        str(UUID(info["confirmationId"])) == info["confirmationId"], "confirmation identifier"
                    )
                    # Closing the dialog issues no enrollment. The only network
                    # action must be one unauthenticated key exchange.
                    check(not success(await owner.get("targets"))["items"], "unexpected target")
                    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                        for table in ("approved_bindings", "target_passwords", "connection_attempts"):
                            check(not conn.execute(f"SELECT 1 FROM {table}").fetchone(), "published object")
                    expected += ["exchange", "closed"]
                    async with asyncio.timeout(3):
                        while (WORK / "actions").read_text().splitlines() != expected:
                            await asyncio.sleep(0.025)
            check((WORK / "actions").read_text().splitlines() == expected, "no authentication")
            finish()
            print(
                "PASS",
                "Rust" if rust else "Python",
                "H044 exact fingerprint, no authentication or publication",
                flush=True,
            )


async def confirming_endpoint(address, key, report):
    import asyncssh

    alternate = asyncssh.generate_private_key("ssh-ed25519")
    phase = WORK / "phase"
    phase.write_text("unknown")

    class Rejecting(asyncssh.SSHServer):
        def connection_made(self, conn):
            report("exchange")

        async def begin_auth(self, username):
            # The driver can inspect the pin before any password is offered.
            report("begin " + username)
            async with asyncio.timeout(4):
                while phase.read_text() == "hold":
                    await asyncio.sleep(0.02)
            return True

        def password_auth_supported(self):
            return True

        def validate_password(self, username, password):
            report("declined")
            return False

    versions = {
        "linux": "OpenSSH_9.0p1 Ubuntu",
        "windows": "OpenSSH_for_Windows_9.5",
        "unknown": "fixture",
        "changed": "fixture",
    }
    async with await asyncssh.create_server(
        Rejecting, address, 22, config=None, server_host_keys=[key], server_version="fixture"
    ) as listener:
        (WORK / "ready").write_text(
            json.dumps(
                {
                    "fingerprint": key.get_fingerprint(),
                    "alternate": alternate.get_fingerprint(),
                    "public": key.export_public_key().decode().strip(),
                }
            )
        )
        current = "unknown"
        async with asyncio.timeout(90):
            while not (WORK / "done").exists():
                mode = phase.read_text()
                if mode in versions and mode != current:
                    listener.update(
                        server_host_keys=[alternate if mode == "changed" else key],
                        server_version=versions[mode],
                    )
                    current = mode
                    report(mode)
                await asyncio.sleep(0.02)


class Peer:
    def __init__(self, root, platform, state, rust):
        self.root = root
        self.platform = platform
        self.address = str(IPv4Address((root / "address").read_text()))
        self.host = json.loads((root / "ready").read_text())
        self.probe = dict(address=self.address, port=22, linuxUser=LOGIN)
        self.rust = rust
        known = "ssh-first-use-known-hosts" if platform == "linux" else "windows-first-use-known-hosts"
        self.path = state / (f"trusted-{self.address}-22.json" if rust else known)
        self.phase = root / "phase"

    def events(self):
        return (self.root / "actions").read_text().splitlines()

    async def switch(self, mode):
        before = len(self.events())
        self.phase.write_text(mode)
        async with asyncio.timeout(3):
            while mode not in self.events()[before:]:
                await asyncio.sleep(0.015)

    async def discover(self, actor, platform="unknown", *, changed=False):
        from rust_diff import check
        from rust_fixture import success

        before = len(self.events())
        response = success(await actor.post(CHECK, json=self.probe))
        check(response["sshPlatform"] == platform, "advertised platform")
        check(response["fingerprint"] == self.host["alternate" if changed else "fingerprint"], "observed key")
        check(self.events()[before:] == ["exchange"], "authentication during discovery")
        return str(UUID(response["confirmationId"]))

    async def known(self, actor):
        from rust_diff import check
        from rust_fixture import success

        before = self.events()
        info = success(await actor.post(CHECK, json=self.probe))
        check(
            info["sshPlatform"] == self.platform
            and info["confirmationId"] is None
            and info["fingerprint"] is None,
            "learned host",
        )
        check(before == self.events(), "learned endpoint dialed")

    def stored(self):
        from rust_diff import check

        value = self.path.read_text()
        stat = self.path.lstat()
        check(
            self.path.is_file()
            and not self.path.is_symlink()
            and stat.st_nlink == 1
            and stat.st_mode & 0o777 == 0o600,
            "private pin",
        )
        key = self.host["public"]
        if self.rust:
            check(json.loads(value) == dict(os=self.platform, key=key), "Rust platform pin")
        else:
            check(value == f"{self.address} {key}\n", "Python platform pin")
        return stat.st_ino, stat.st_mtime_ns

    async def submit(self, actor, code, detail, *, other=False, status=409, extra=None):
        from rust_diff import check

        platform = self.platform
        if other:
            platform = "windows" if platform == "linux" else "linux"
        data = {
            "label": "fixture",
            "address": self.address,
            "port": 22,
            platform + "User": LOGIN,
            "credential": {
                "method": "password",
                "operationId": str(uuid4()),
                "password": secrets.token_urlsafe(24),
            },
        }
        if code:
            data["confirmationId"] = code
        response = await actor.post(ENROLL[platform], json=data | (extra or {}))
        check(response.status_code == status, ("confirmation", platform, status, response.status_code))
        check(
            detail in response.json()["detail"] and data["credential"]["password"] not in response.text,
            ("stage", detail),
        )

    async def choose(self, *confirmations):
        from rust_diff import check

        before = len(self.events())
        self.phase.write_text("hold")
        requests = [
            asyncio.create_task(self.submit(actor, code, "认证失败")) for actor, code in confirmations
        ]
        count = len(requests)
        login = LOGIN.lower() if self.platform == "windows" else LOGIN
        try:
            async with asyncio.timeout(4):
                while not any(r.done() for r in requests) and len(self.events()) < before + 2 * count:
                    await asyncio.sleep(0.015)
            check(
                sorted(self.events()[before:]) == sorted(["exchange", "begin " + login] * count),
                "credential exchange count",
            )
            pin = self.stored()
        finally:
            self.phase.write_text("release")
            await asyncio.gather(*requests)
        check(
            self.stored() == pin and self.events()[before + 2 * count :] == ["declined"] * count,
            "failed login changed pin",
        )
        return pin


async def choices(owner, device, member, peers):
    from rust_diff import check

    linux, windows = peers
    # A software identifier binds the route. A wrong choice may not spend
    # the token. Keep a second pending confirmation for each current key.
    for peer in peers:
        await peer.switch(peer.platform)
        peer.identified = await peer.discover(member, peer.platform)
        await peer.submit(member, peer.identified, "确认已失效", other=True)
        await peer.switch("unknown")
        peer.pending = await peer.discover(owner)
    unsavable = await linux.discover(owner)
    await linux.switch("changed")
    changed = await linux.discover(owner, changed=True)
    await linux.switch("unknown")
    before = [p.events() for p in peers]
    await linux.submit(device, linux.pending, "确认已失效")
    await linux.submit(member, linux.pending, "确认已失效")
    await linux.submit(owner, linux.pending, "确认已失效", extra={"linuxUser": LOGIN.lower()})
    await windows.submit(owner, linux.pending, "确认已失效")
    await linux.submit(owner, linux.pending, "确认已失效", extra={"port": 2222})
    await linux.submit(owner, linux.pending, "", extra={"windowsUser": LOGIN}, status=422)
    # Only this fixture's private state becomes read-only. A failed write
    # neither starts authentication nor makes the in-memory pin visible.
    directory = linux.path.parent
    previous = directory.stat().st_mode & 0o777
    try:
        directory.chmod(0o500)
        await linux.submit(owner, unsavable, "无法保存 SSH 主机指纹", status=503)
    finally:
        directory.chmod(previous)
    await linux.submit(owner, unsavable, "确认已失效")
    check(
        [p.events() for p in peers] == before and not any(p.path.exists() for p in peers), "premature trust"
    )
    for peer in peers:
        # Race two owners on the first publication, then check a sequential
        # equivalent confirmation on the other endpoint.
        if peer is linux:
            peer.saved = await peer.choose((owner, peer.pending), (member, peer.identified))
        else:
            peer.saved = await peer.choose((owner, peer.pending))
            check(await peer.choose((member, peer.identified)) == peer.saved, "identical key rewritten")
        before = peer.events()
        await peer.submit(owner, peer.pending, "确认已失效")
        await peer.submit(member, peer.identified, "确认已失效")
        await peer.submit(owner, peer.pending, "独立", status=403, other=True)
        await peer.known(owner)
        check(peer.events() == before, "replay reached host")
    check(not list(directory.glob(".private-write-*")), "unreleased publication stage")
    before = linux.events()
    await linux.submit(owner, changed, "指纹已变化")
    await linux.submit(owner, changed, "确认已失效")
    check(linux.events() == before, "conflicting confirmation reached host")
    await linux.switch("changed")
    before = len(linux.events())
    await linux.submit(owner, None, "主机指纹不匹配")
    check(linux.events()[before:] == ["exchange"], "changed host offered credentials")
    await linux.switch("unknown")
    for peer in peers:
        check(peer.stored() == peer.saved, "a second choice overwrote trust")


async def confirm():
    from rust_cli import free_port
    from rust_contract import checked, finish
    from rust_diff import check, private_environment
    from rust_fixture import login, success
    from test_rust_accounts import USERS, rotate

    for rust in (False, True):
        checked.clear()
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            root = Path(tmp)
            state = root / ("state" if rust else "reference")
            peers = [Peer(WORK, "linux", state, rust), Peer(WORK / "peer", "windows", state, rust)]
            networks = tuple(peer.address + "/32" for peer in peers)
            password = secrets.token_urlsafe(24)
            worker = secrets.token_urlsafe(24)
            for restart in (False, True):
                port = free_port()
                url = f"https://127.0.0.1:{port}"
                async with service(root, port, rust, automatic=networks, restart=restart) as (
                    initial,
                    cert,
                    db,
                ):
                    async with login(url, cert.parent, password if restart else initial) as owner:
                        if restart:
                            for peer in peers:
                                await peer.known(owner)
                                check(peer.stored() == peer.saved, "pin changed on restart")
                        else:
                            admin = await rotate(owner, initial, password)
                            success(await owner.post(USERS, json=dict(username="tester", password=worker)))
                            async with (
                                login(url, cert.parent, password) as device,
                                login(url, cert.parent, worker, "tester") as member,
                            ):
                                profile = await rotate(member, worker, secrets.token_urlsafe(24))
                                check(
                                    admin["workspace"]["id"] != profile["workspace"]["id"],
                                    "isolated workspaces",
                                )
                                check(
                                    owner.headers["X-RC-Device"] != device.headers["X-RC-Device"],
                                    "distinct devices",
                                )
                                await choices(owner, device, member, peers)
                        check(not success(await owner.get("targets"))["items"], "unexpected target")
                    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                        for table in (
                            "targets",
                            "approved_bindings",
                            "target_passwords",
                            "connection_attempts",
                        ):
                            check(
                                not conn.execute(f"SELECT 1 FROM {table}").fetchone(),
                                "publication after failed auth",
                            )
        finish()
        print(
            "PASS",
            "Rust" if rust else "Python",
            "H044 confirmed Linux/Windows pins before authentication, scope, rotation and restart",
            flush=True,
        )


async def reload_endpoint(address, key, report):
    """Only the synthetic Windows proxy is emulated. Never execute commands."""
    import asyncssh
    from rust_fixture import ACTIVE, Fixture, proxy_channel
    from websockets.asyncio.server import unix_serve

    fixture = Fixture(WORK)
    fixture.loaded.clear()
    fixture.pending = None
    fixture.running = False
    fixture.saved = {ACTIVE}
    (WORK / "secret").write_text(fixture.password)
    alternate = asyncssh.generate_private_key("ssh-ed25519")
    phase = WORK / "phase"
    current = "original"
    phase.write_text(current)

    class Windows(asyncssh.SSHServer):
        def connection_made(self, conn):
            report("exchange")

        def password_auth_supported(self):
            return True

        def validate_password(self, username, password):
            report("authentication")
            return username == LOGIN.lower() and password == fixture.password

    async def channel(process):
        if process.term_type is not None or process.command != "cmd.exe /d /c codex app-server proxy":
            report("unexpected")
            process.exit(1)
            return
        report("proxy")
        await proxy_channel(process, fixture.path)

    async with (
        unix_serve(fixture.handle, path=str(fixture.path)),
        await asyncssh.create_server(
            Windows,
            address,
            22,
            config=None,
            encoding=None,
            server_host_keys=[key],
            server_version="OpenSSH_for_Windows_9.5",
            process_factory=channel,
        ) as listener,
    ):
        (WORK / "ready").write_text(
            json.dumps(
                {
                    "fingerprint": key.get_fingerprint(),
                    "public": key.export_public_key().decode().strip(),
                    "alternate": alternate.get_fingerprint(),
                    "other": alternate.export_public_key().decode().strip(),
                }
            )
        )
        async with asyncio.timeout(90):
            while not (WORK / "done").exists():
                mode = phase.read_text()
                if mode in ("original", "changed") and mode != current:
                    listener.update(server_host_keys=[alternate if mode == "changed" else key])
                    current = mode
                    report(mode)
                await asyncio.sleep(0.05)


async def reject_linux_key_for_windows(owner, path, peer):
    from rust_diff import check
    from rust_fixture import success

    before = len(peer.events())
    result = await owner.post(path + "/reconnect", json=dict(operationId=str(uuid4())))
    status = success(result)
    async with asyncio.timeout(5):
        while status["state"] == "connecting":
            await asyncio.sleep(0.04)
            status = success(await owner.get(path + "/status"))
    check(
        result.status_code == 202
        and status["state"] == "failed"
        and status["errorCode"] == "ssh_host_identity"
        and peer.events()[before:] == ["exchange"],
        ("cross-platform key", status["state"], status.get("errorCode")),
    )
    await peer.switch("original")


async def reload_pins():
    from rust_cli import free_port
    from rust_contract import checked, finish
    from rust_diff import check, private_environment
    from rust_fixture import login, success
    from test_rust_accounts import rotate

    for rust, rotated in ((False, False), (True, False), (False, True), (True, True)):
        checked.clear()
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            root = Path(tmp)
            state = root / ("state" if rust else "reference")
            peer = Peer(WORK, "windows", state, rust)
            linux = Peer(WORK, "linux", state, rust)
            if rust:
                linux.path = state / f"trusted-linux-{peer.address}-22.json"
            allowed = dict(automatic=(peer.address + "/32",))
            neighbor = IPv4Address(int(IPv4Address(peer.address)) ^ 1)
            excluded = dict(automatic=(f"{neighbor}/32",))
            linux_only = dict(first_use=peer.address + "/32")
            mixed = excluded | linux_only
            password = secrets.token_urlsafe(24)
            before = len(peer.events())
            port = free_port()
            async with (
                service(root, port, rust, **allowed) as (initial, cert, _),
                login(f"https://127.0.0.1:{port}", cert.parent, initial) as owner,
            ):
                await rotate(owner, initial, password)
                token = await peer.discover(owner, "windows")
                secret = (WORK / "secret").read_text()
                data = dict(
                    address=peer.address,
                    port=22,
                    windowsUser=LOGIN,
                    label="Windows fixture",
                    confirmationId=token,
                    credential=dict(
                        operationId=str(uuid4()), method="password", password=secret, remember=True
                    ),
                )
                response = await owner.post(ENROLL["windows"], json=data)
                target = success(response)
                check(response.status_code == 201 and target["state"] == "online", "first enrollment")
                path = f"targets/{target['targetId']}"
                check(success(await owner.get(path + "/credentials"))["savedPassword"], "saved credential")
                saved = peer.stored()
                # An explicit stop removes automatic restore races from the H075 checks.
                success(
                    await owner.post(
                        path + "/disconnect", json={"connectionEpoch": target["connectionEpoch"]}
                    )
                )
            snapshot = peer.events()
            check(snapshot[before:] == ["exchange", "exchange", "authentication", "proxy"], "initial SSH")
            for policy in (excluded, linux_only, mixed, allowed):
                port = free_port()
                async with (
                    service(root, port, rust, restart=True, **policy) as (_, cert, _),
                    login(f"https://127.0.0.1:{port}", cert.parent, password) as owner,
                ):
                    if policy is excluded:
                        denied = await owner.post(CHECK, json=peer.probe)
                        check(
                            denied.status_code == 403 and "网段" in denied.json()["detail"], "excluded host"
                        )
                    elif policy is linux_only:
                        # A fresh challenge is mandatory. No Windows pin or
                        # saved credential authorizes this Linux account.
                        if rotated:
                            await peer.switch("changed")
                            snapshot.append("changed")
                            linux.host["public"] = linux.host["other"]
                        token = await linux.discover(owner, "linux", changed=rotated)
                        snapshot.append("exchange")
                        await linux.submit(owner, None, "不在部署的可信主机范围内", status=403)
                        await peer.submit(owner, None, "未配置为可信 Windows 主机", status=403)
                        check(not linux.path.exists() and peer.events() == snapshot, "implicit Linux grant")
                        await linux.submit(owner, token, "认证失败")
                        snapshot.extend(["exchange", "authentication"])
                        linux.saved = linux.stored()
                        await linux.known(owner)
                        await linux.submit(owner, token, "确认已失效")
                    else:
                        # With automatic detection enabled, Windows keys also
                        # block Linux aliases outside the automatic range.
                        await (peer if policy is allowed else linux).known(owner)
                        if rotated and policy is mixed:
                            await linux.submit(owner, None, "认证失败")
                            snapshot.extend(["exchange", "authentication"])
                        else:
                            await linux.submit(owner, None, "此主机已配置为 Windows 原生环境")
                        check(linux.stored() == linux.saved, "Linux record changed on restart")
                        if rotated and policy is allowed:
                            await reject_linux_key_for_windows(owner, path, peer)
                            snapshot.extend(["exchange", "original"])
                    result = await owner.post(path + "/reconnect", json=dict(operationId=str(uuid4())))
                    if policy is allowed:
                        status = success(result)
                        check(result.status_code == 202, "permitted restart")
                        async with asyncio.timeout(6):
                            while status["state"] != "online":
                                await asyncio.sleep(0.05)
                                status = success(await owner.get(path + "/status"))
                        check(status["connectionEpoch"] != target["connectionEpoch"], "new epoch")
                    else:
                        check(
                            result.status_code == 409
                            and result.json()["code"] == "HTTP_409"
                            and result.json()["detail"]
                            == "此 Windows 环境不在可信 SSH 范围内，或当前部署启用了独立 Socket 归属策略。",
                            ("blocked reconnect", result.status_code, result.json().get("code")),
                        )
                check(peer.stored() == saved, "network change mutated host pin")
                if policy is not allowed:
                    check(peer.events() == snapshot, "out-of-policy SSH")
            check(peer.events()[len(snapshot) :] == ["exchange", "authentication", "proxy"], "restored SSH")
        finish()
        print(
            "PASS",
            "Rust" if rust else "Python",
            "Windows H044/H075 network narrowing and restore",
            "Linux H044/H030 independent confirmation and Windows precedence",
            "different keys" if rotated else "same key",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--confirm", action="store_true", help="Compare two disposable first-use pins")
    modes.add_argument(
        "--reload", action="store_true", help="Narrow and restore one learned Windows endpoint"
    )
    args = parser.parse_args()
    run(
        args.binary.resolve(strict=True),
        args.dist.resolve(strict=True),
        first_use=True,
        confirm=args.confirm,
        reload_pins=args.reload,
    )
