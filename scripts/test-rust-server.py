"""Exercise the actual headless binary against private, disposable test accounts."""

import argparse
import asyncssh
import asyncio
import json
import os
import pwd
from pathlib import Path
import secrets
import shutil
import sysconfig
import ipaddress
import subprocess
import tempfile
import time
from contextlib import contextmanager

from rust_contract import finish, verify_test_store
from rust_stubs import inventory
from rust_cli import auth_check, free_port, start
from rust_fixture import (
    Fixture,
    ENROLL,
    PIN_SETTING,
    MACOS,
    login,
    success,
    connection_check,
    session_check,
    TURN,
    approval,
    private_codex,
    native_check,
    proxy_check,
    recovery_check,
    restart_check,
)

ROOT = Path(__file__).resolve().parents[1]


async def browser_check(**data):
    browser = await asyncio.create_subprocess_exec(
        "node", "scripts/rust-browser.mjs", stdin=subprocess.PIPE, cwd=ROOT
    )
    await asyncio.wait_for(browser.communicate(json.dumps(data).encode()), 100)
    assert browser.returncode == 0


async def exercise(executable, profile, url, root, password, browser, verify_missing_order):
    async with Fixture(profile.parent).listen() as host:
        with profile.open("a") as f:
            f.write(f"{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n")
        with start(executable, profile) as second:
            assert not second
            path, epoch = await connection_check(host, url, root, password)
            stubs = await asyncio.to_thread(
                inventory, executable, url, root, verify_missing_order=verify_missing_order
            )
            await session_check(host, url, root, password, path, epoch, stubs)
            if browser:
                host.running = True
                await host.emit("turn/started", turn={"id": TURN, "status": "inProgress", "items": []})
                host.pending = approval()
                host.pending["id"] = 43
                host.pending["params"]["itemId"] = "browser-request"
                await host.broadcast(host.pending)
                await browser_check(url=url, password=password)
                assert host.responses[-1]["result"] == {"decision": "decline"}
                assert host.calls("turn/steer")[-1]["input"] == [
                    {"type": "text", "text": "Interactive fixture"}
                ]
            print("PASS: restart without credential reset")
            epoch = await recovery_check(host, url, root, password, path)
        verify_test_store(root, host, password)
        with start(executable, profile) as third:
            assert not third
            await restart_check(host, url, root, password, path, epoch)


async def native_smoke(executable):
    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        profile = parent / "rc.toml"
        profile.write_text(
            f"port={port}\nconfig_dir='isolated'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
        )
        host = Fixture(parent)
        async with private_codex(host), host.listen(native=True):
            with start(executable, profile) as initial:
                root = parent / "isolated"
                password = auth_check(url, root, initial)
                await native_check(host, url, root, password)


async def self_binding(executable):
    # Resolve the process account without ever contacting an actual sshd.
    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        root = parent / "isolated"
        profile = parent / "rc.toml"
        profile.write_text(
            f"port={port}\nconfig_dir='isolated'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
        )
        async with Fixture(parent).listen() as host:
            host.uid = os.geteuid()
            host.login = pwd.getpwuid(host.uid).pw_name
            host.expected_path = "macos-default" if MACOS else str(host.path)
            with start(executable, profile) as initial:
                password = auth_check(url, root, initial)
                async with login(url, root, password) as c:
                    owner = success(await c.get("auth/session"))["user"]["id"]
                    assert (await c.post(ENROLL, json=host.enrollment())).status_code == 403
                    assert not host.auth
                    temp = secrets.token_urlsafe(24)
                    success(
                        await c.post(
                            "admin/users",
                            json={"username": "otheradmin", "platformRole": "admin", "password": temp},
                        )
                    )
            with profile.open("a") as f:
                f.write(
                    f"self_ssh_endpoint='127.0.0.1:{host.port}'\nself_ssh_owner_user_id='{owner}'\nself_ssh_socket='{host.expected_path}'\n"
                )
            with start(executable, profile):
                async with login(url, root, temp, "otheradmin") as other:
                    success(
                        await other.post(
                            "auth/password",
                            json={"currentPassword": temp, "newPassword": secrets.token_urlsafe(24)},
                        )
                    )
                    del other.headers["X-RC-Device"]
                    other.headers["X-RC-Device"] = success(await other.get("auth/session"))["deviceId"]
                    assert (await other.post(ENROLL, json=host.enrollment())).status_code == 403
                    assert not host.auth
                    async with login(url, root, password) as c:
                        online = success(await c.post(ENROLL, json=host.enrollment(remember=False)))
                        assert host.paths == [host.expected_path]
                        assert len(host.auth) == 1 and host.commands[0] == "/usr/bin/id -u"
                        assert (
                            await other.get("targets/" + online["targetId"] + "/status")
                        ).status_code == 404
                        assert not success(await other.get("targets"))["items"]
            print(
                "PASS: local service account denied by default, explicit owner only, admin has no target access"
            )


def smoke(executable, browser, verify_missing_order=False):
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "rc.toml"
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        profile.write_text(f"port={port}\nconfig_dir='isolated'\n")
        cmd = [executable, "-c", profile]
        with start(executable, profile) as initial:
            assert initial
            root = Path(tmp) / "isolated"
            password = auth_check(url, root, initial)
            assert subprocess.run([*cmd, "--check"], capture_output=True).returncode == 0
            assert subprocess.run(cmd, capture_output=True, timeout=10).returncode != 0
            print("PASS: HTTPS, cookies, password rotation, device isolation, CLI checks and port conflict")
        asyncio.run(exercise(executable, profile, url, root, password, browser, verify_missing_order))


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=25).strip()


@contextmanager
def remote_fixture(work, executable):
    # No published ports and no access to the caller's workspace, credentials or home.
    deps = Path(sysconfig.get_paths()["purelib"])
    if sysconfig.get_python_version() != "3.13" or not deps.is_dir():
        raise RuntimeError("The container fixture uses the repository's Linux Python 3.13 venv")
    name = "rust-rc-fixture-" + secrets.token_hex(6)
    secret = secrets.token_urlsafe(32)
    (work / "secret").write_text(secret)
    for path in [
        "scripts/rust_proxy_host.py",
        "scripts/rust_fixture.py",
        "scripts/rust_cli.py",
        "scripts/rust_contract.py",
        "scripts/fixtures/windows.ps1",
    ]:
        shutil.copy(ROOT / path, work)
    docker("network", "create", "--internal", name)
    container = None
    try:
        container = docker(
            "run",
            "-d",
            "--network",
            name,
            "--security-opt=no-new-privileges",
            "--cap-drop=ALL",
            "--read-only",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            f"{work}:/work",
            "-v",
            f"{deps}:/deps:ro",
            "-v",
            f"{executable.resolve()}:/usr/local/bin/codex-rc:ro",
            "-v",
            f"{ROOT}/backend/codex_rc:/backend/codex_rc:ro",
            "--tmpfs",
            "/tmp:size=64m,mode=1777",
            "-w",
            "/work",
            "-e",
            "PYTHONPATH=/deps:/backend",
            "codex-rc-builder:local",
            "python",
            "-B",
            "rust_proxy_host.py",
        )
        config = json.loads(docker("inspect", "--format", "{{json .NetworkSettings.Networks}}", container))
        address = ipaddress.ip_address(config[name]["IPAddress"])
        assert address.is_private and not address.is_loopback
        deadline = time.monotonic() + 10
        while not (work / "ports.json").exists():
            if time.monotonic() > deadline:
                raise RuntimeError("Isolated SSH fixture did not start")
            time.sleep(0.05)
        docker(
            "exec",
            container,
            "python",
            "-B",
            "-c",
            "import sys; from rust_cli import lan_check; lan_check(sys.argv[1])",
            str(address),
        )
        print("PASS: isolated LAN and loopback HTTPS, trusted SAN, origin and host restrictions")
        yield str(address), json.loads((work / "ports.json").read_text()), secret
    finally:
        if container:
            (work / "done").touch()
            try:
                docker("wait", container)
            finally:
                docker("rm", "-f", container)
        docker("network", "rm", name)


async def proxy_smoke(executable, browser=False, verify_macos_boundary=False):
    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        work = parent / "host"
        work.mkdir()
        port = free_port()
        profile = parent / "rc.toml"
        url = f"https://127.0.0.1:{port}"
        with remote_fixture(work, executable) as (address, ports, secret):
            profile.write_text(
                f"port={port}\nconfig_dir='isolated'\nssh_direct_only=true\n"
                "windows_ssh_known_hosts='windows'\nmacos_ssh_known_hosts='macos'\n"
            )
            for platform, details in ports.items():
                path = parent / platform
                path.write_text(f"[{address}]:{details['port']} {details['pin']}\n")
                path.chmod(0o600)
            with start(executable, profile) as initial:
                root = parent / "isolated"
                password = auth_check(url, root, initial)
                await proxy_check(url, root, password, address, ports, secret, work)

            assert ports["macos"]["port"] == 22
            profile.write_text(
                f"port={port}\nconfig_dir='discovery'\nssh_direct_only=true\n"
                f"ssh_auto_first_use_networks=['{address}/32']\n"
            )
            with start(executable, profile) as initial:
                root = parent / "discovery"
                password = auth_check(url, root, initial)
                async with login(url, root, password) as user, login(url, root, password) as peer:
                    before = (work / "actions").read_text()
                    query = dict(address=address, port=22, linuxUser="alpha")
                    for invalid in [dict(query, port=23), dict(query, address="127.0.0.1")]:
                        assert (await user.post("ssh-host-check", json=invalid)).status_code == 403
                    challenge = success(await user.post("ssh-host-check", json=query))
                    pin = asyncssh.import_public_key(ports["macos"]["pin"])
                    assert challenge["sshPlatform"] == "unknown"
                    assert challenge["fingerprint"] == pin.get_fingerprint()
                    enroll = dict(
                        address=address,
                        port=22,
                        label="Prompt",
                        macosUser="alpha",
                        confirmationId=challenge["confirmationId"],
                        credential={
                            "method": "password",
                            "password": secret,
                            "operationId": secrets.token_hex(16),
                        },
                    )
                    assert (await peer.post("enroll-macos-ssh", json=enroll)).status_code == 403
                    assert (await user.post("enroll-macos-ssh", json=enroll)).status_code == 409
                    assert (work / "actions").read_text() == before
                    challenge = success(await user.post("ssh-host-check", json=query))
                    enroll["confirmationId"] = challenge["confirmationId"]
                    approved = success(await user.post("enroll-macos-ssh", json=enroll))
                    assert approved["state"] == "online"
                    known = success(await user.post("ssh-host-check", json=query))
                    assert known["sshPlatform"] == "macos" and not known.get("confirmationId")
                    print("PASS: isolated first-use confirmation bound to private host, device and account")

            if browser:
                profile.write_text(
                    f"port={port}\nconfig_dir='mobile'\nssh_direct_only=true\n"
                    "macos_ssh_known_hosts='macos'\nwindows_ssh_known_hosts='windows'\n"
                )
                with start(executable, profile) as initial:
                    password = auth_check(url, parent / "mobile", initial)
                    await browser_check(
                        url=url,
                        password=password,
                        mac={"address": address, "password": secret, "verifyBoundary": verify_macos_boundary},
                    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--native", action="store_true", help="Also exercise a fresh isolated Codex CLI")
    parser.add_argument(
        "--proxies",
        action="store_true",
        help="Also exercise synthetic Windows and macOS targets in a private Docker network",
    )
    parser.add_argument(
        "--verify-missing-order",
        action="store_true",
        help="Require the known H114 405 gap and test all remaining routes. The default requires H114.",
    )
    parser.add_argument(
        "--verify-macos-boundary",
        action="store_true",
        help="Verify the mainline UI stops after macOS discovery without sending credentials.",
    )
    args = parser.parse_args()
    if args.verify_macos_boundary and not (args.browser and args.proxies):
        parser.error("--verify-macos-boundary requires --browser and --proxies")
    executable = args.executable.resolve(strict=True)
    smoke(executable, args.browser, args.verify_missing_order)
    asyncio.run(self_binding(executable))
    if args.native:
        asyncio.run(native_smoke(executable))
    if args.proxies:
        asyncio.run(proxy_smoke(executable, args.browser, args.verify_macos_boundary))
    finish()


if __name__ == "__main__":
    main()
