"""F24-111. Run a Linux executable with bundled Vue assets and disposable SSH peers.

Host entry: test_rust_platform_package.py BINARY --dist frontend/dist [--browser].
The standard network-none runner exercises Linux only. From the host the two
simulated proxy targets additionally run in a separate internal Docker network.
"""

import argparse
import asyncio
import base64
from contextlib import AsyncExitStack, closing, contextmanager
import ipaddress
import json
import os
from pathlib import Path
import platform
import secrets
import sqlite3
import ssl
import subprocess
import tempfile
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from rust_build_source import MATRIX_FILES, matrix_option
from rust_soak_container import ROOT, isolated, mount, node_modules, scratch_parent, worker
from rust_soak_evidence import build_context, require, require_host, require_source


def assets(url, cert, dist, password, browser):
    import hashlib

    import httpx
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from test_rust_assets import exercise

    if browser:
        key = x509.load_pem_x509_certificate(cert.read_bytes()).public_key()
        spki = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()
        subprocess.run(["node", ROOT / "scripts/rust_assets_browser.mjs", url, pin], check=True, timeout=55)
    tls = ssl.create_default_context(cafile=str(cert))
    with httpx.Client(base_url=url, verify=tls, trust_env=False, timeout=8) as client:
        del client.headers["accept-encoding"]
        checks = exercise(dist, client, password, rust=True)
        require(client.get("/api/v2/health/ready").json()["status"] == "ready", "Unready package")
        require(
            all(
                "javascript" in mime
                for label, mime in checks
                if label.split()[1].endswith(".js") and (dist / label.split()[1][1:]).is_file()
            ),
            "Wrong script MIME",
        )
        return len(checks)


async def linux(args, root):
    from rust_cli import free_port
    from rust_diff import db_snapshot, start_rust
    from rust_fixture import ACTIVE, ENROLL, eventually, login, success
    from test_rust_accounts import rotate
    from test_rust_active_catalog import Directory
    from test_rust_workspace_frames import first, ping, pong, stream

    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Directory(root).listen() as host, AsyncExitStack() as devices:
        with start_rust(root, port, args.binary) as (initial, cert, db):
            count = await asyncio.to_thread(assets, url, cert, args.dist, initial, args.browser)
            admin = await devices.enter_async_context(login(url, cert.parent, initial))
            password = secrets.token_urlsafe(24)
            await rotate(admin, initial, password)
            host.write_pin(False)
            refused = await admin.post(ENROLL, json=host.enrollment())
            require(
                refused.status_code == 409
                and "指纹不匹配" in refused.json()["detail"]
                and not host.auth
                and not host.paths,
                "Stale host pin",
            )
            host.write_pin()
            target = success(await admin.post(ENROLL, json=host.enrollment()))
            path, epoch = "targets/" + target["targetId"], target["connectionEpoch"]
            require(target["state"] == "online", "Offline Linux target")
            require(target["binding"]["hostFingerprint"] == host.key.get_fingerprint(), "Wrong pin")
            require(set(host.paths) == {host.expected_path}, "Unexpected StreamLocal destination")
            require(set(host.commands) == {"/usr/bin/id -u"}, "Wrong identity probe")
            async with stream(admin, cert.parent) as ws:
                require((await first(ws))[path.split("/")[1]]["epoch"] == epoch, "Wrong WSS generation")
                await ws.send(ping(1))
                await pong(ws, 1)
        snapshot = db_snapshot(db)
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            require(
                conn.execute("SELECT count(*) FROM target_passwords").fetchone() == (1,), "Missing target"
            )
        with start_rust(root, port, args.binary) as (again, cert, reopened):
            require(again is None and db == reopened and snapshot == db_snapshot(db), "Store replaced")
            session = success(await admin.get("auth/session"))
            require(session["deviceId"] == admin.headers["X-RC-Device"], "Lost device on reopen")
            async with stream(admin, cert.parent) as ws:
                await first(ws)

                async def restored():
                    status = success(await admin.get(path + "/status"))
                    return status["connectionEpoch"] if status["state"] == "online" else None

                require(await eventually(restored, seconds=12) != epoch, "Stale generation on reopen")
                rows = success(await admin.get(path + "/active-threads"))
                require(rows["loadedIds"] == [ACTIVE] and len(host.auth) == 2, "Wrong restored target")
                require(not host.unexpected and not host.responses, "Unrequested operation")
    return count


async def endpoint():
    """Only the proxy fixtures are visible here. No binary, database or service configuration."""
    from rust_proxy_host import Endpoint

    root = Path("/work")
    (root / "secret").write_text(secrets.token_urlsafe(32))
    (root / "actions").touch()
    async with AsyncExitStack() as stack:
        ports = {}
        for name in ("windows", "macos"):
            server = Endpoint(name)
            server.running.add("alpha")
            ports[name] = await server.serve(stack)
            for fixture in server.users.values():
                fixture.loaded.clear()
                fixture.pending = None
                fixture.running = False
        (root / "ports").write_text(json.dumps(ports))
        (root / "ready").touch()
        async with asyncio.timeout(120):
            while not (root / "done").exists():
                await asyncio.sleep(0.1)


async def proxies(args, root):
    from rust_cli import free_port
    from rust_diff import start_rust
    from rust_fixture import login, success
    from test_rust_accounts import rotate

    metadata = Path("/peer")
    address = (metadata / "address").read_text()
    ports = json.loads((metadata / "ports").read_bytes())
    secret = (metadata / "secret").read_text()
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    config = root / "test.toml"
    config.write_text(
        f"port={port}\nconfig_dir='state'\nssh_direct_only=true\n"
        "windows_ssh_known_hosts='windows'\nmacos_ssh_known_hosts='macos'\n"
    )
    for name, info in ports.items():
        (root / name).write_text(f"[{address}]:{info['port']} {info['pin']}\n")
    with start_rust(root, port, args.binary) as (initial, cert, _):
        async with login(url, cert.parent, initial) as owner:
            await rotate(owner, initial, secrets.token_urlsafe(24))
            targets = set()
            for name in ("windows", "macos"):
                host = dict(address=address, port=ports[name]["port"])
                detected = success(await owner.post("ssh-host-check", json=host | {"linuxUser": "alpha"}))
                require(detected["sshPlatform"] == name, "Platform mismatch")
                body = host | {
                    "label": name,
                    f"{name}User": "alpha",
                    "credential": dict(operationId=str(uuid4()), method="password", password=secret),
                }
                result = success(await owner.post(f"enroll-{name}-ssh", json=body))
                require(
                    result["state"] == "online"
                    and result["binding"]["sshPlatform"] == name
                    and result["binding"]["socketPath"] == name + "-default",
                    "Wrong proxy",
                )
                target = result["targetId"]
                page = success(await owner.get(f"targets/{target}/threads"))
                require(
                    page["epoch"] == result["connectionEpoch"]
                    and page["targetId"] == target
                    and len(page["threads"]) == 2,
                    "Missing proxy catalog",
                )
                targets.add(target)
            require(len(targets) == 2, "Merged platforms")


def probe(args):
    import rust_contract
    from rust_diff import private_environment

    with tempfile.TemporaryDirectory(prefix="rc-中文 ", dir=scratch_parent()) as tmp:
        root = Path(tmp)
        with (
            private_environment(root),
            patch.dict(
                os.environ,
                {
                    "TEMP": os.environ["TMPDIR"],
                    "TMP": os.environ["TMPDIR"],
                    "PATH": "/usr/local/bin:/usr/bin:/bin",
                },
            ),
        ):

            def context():
                return build_context(args.binary, args.dist, matrix_source=args.matrix_source)

            build = context()
            if args.matrix_source:
                require_host(build)  # context() already verified both sources against the pinned evidence.
            else:
                require_source(build)
            checks = []
            if Path("/peer/ports").is_file():
                asyncio.run(asyncio.wait_for(proxies(args, root), 40))
                checks.extend(["ssh-windows-proxy-simulated", "ssh-macos-proxy-simulated"])
                assets_checked = 0
            else:
                assets_checked = asyncio.run(asyncio.wait_for(linux(args, root), 100))
                checks.extend(["vue", "https", "wss", "sqlite-reopen", "ssh-streamlocal"])
                if args.browser:
                    checks.append("chromium-offline-shell")
            require(
                not rust_contract.issues and not rust_contract.placeholders and rust_contract.checked,
                "Unverified v2 operation",
            )
            require(build == context(), "Input changed during probe")
            return dict(
                system=platform.system(),
                machine=platform.machine(),
                systemRelease=platform.release(),
                libc=platform.libc_ver(),
                clientTls=ssl.OPENSSL_VERSION,
                observerSqlite=sqlite3.sqlite_version,
                build=build,
                executableBytes=args.binary.stat().st_size,
                assetChecks=assets_checked,
                checks=checks,
                nativeHostsTested=["linux-x86_64"],
                nativeHostsPending=["windows-x64", "macos-arm64"],
            )


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=20).strip()


@contextmanager
def peer(cmd, image):
    # The real Rust trust policy rejects non-native platforms on loopback. Put
    # the simulated SSH server on a different, unpublished, internal-only IP.
    network = "rc-package-" + secrets.token_hex(10)
    with tempfile.TemporaryDirectory(dir=scratch_parent()) as tmp:
        root = Path(tmp)
        for name in ("home", "cache", "temp", "work"):
            (root / name).mkdir(mode=0o700)
        work = root / "work"
        docker("network", "create", "--internal", network)
        try:
            target = docker(
                *cmd[1:],
                "-d",
                "--network",
                network,
                *mount(root, "/r", writable=True),
                *mount(work, "/work", writable=True),
                image,
                "python",
                "-B",
                "-c",
                "import asyncio, os; os.umask(0o077); from test_rust_platform_package import endpoint; "
                "asyncio.run(endpoint())",
            )
            try:
                config = json.loads(
                    docker("inspect", "--format", "{{json .NetworkSettings.Networks}}", target)
                )
                ip = ipaddress.IPv4Address(config[network]["IPAddress"])
                require(len(config) == 1 and ip.is_private and not ip.is_loopback, "Expected private peer")
                (work / "address").write_text(str(ip))
                deadline = monotonic() + 12
                while not (work / "ready").exists():
                    require(monotonic() < deadline, "Proxy peer startup timed out")
                    sleep(0.05)
                flags = ["--network", network]
                for item in ("address", "secret", "ports"):
                    flags.extend(mount(work / item, "/peer/" + item))
                yield flags
                require(
                    (work / "actions").read_text().splitlines()
                    == [
                        f"{name} alpha {action}"
                        for name in ("windows", "macos")
                        for action in ("auth", "proxy")
                    ],
                    "Unexpected proxy commands",
                )
            finally:
                (work / "done").touch()
                try:
                    require(docker("wait", target) == "0", "Proxy worker failed")
                finally:
                    docker("rm", "-f", target)
        finally:
            docker("network", "rm", network)


def run(args):
    if Path("/.dockerenv").exists():
        return probe(args)

    def check(cmd, inputs, image, flags, browser=False):
        options = []
        if args.matrix_source:
            for name in MATRIX_FILES:
                path = args.binary.with_name(name)
                require(not path.is_symlink(), "Linked matrix evidence")
                inputs.extend(mount(path, "/" + name))
        if browser:
            options = [
                *mount(ROOT / ".local/verify/browser", "/browser"),
                *mount(node_modules(), "/src/frontend/node_modules"),
                "-e",
                "PLAYWRIGHT_BROWSERS_PATH=/browser",
            ]
        result = worker(
            cmd,
            [
                *flags,
                *inputs,
                *options,
                image,
                "python",
                "-B",
                "scripts/test_rust_platform_package.py",
                "/candidate",
                "--dist",
                "frontend/dist",
                *(["--browser"] if browser else []),
                *(["--matrix-source", *args.matrix_source] if args.matrix_source else []),
            ],
            timeout=145,
        )
        require(result.returncode == 0, "Isolated package probe failed")
        return json.loads(result.stdout.splitlines()[-1])

    with isolated(args) as (_, cmd, inputs, image):
        native = check(cmd, inputs, image, ["--network", "none"], args.browser)
    with isolated(args) as (_, cmd, inputs, image), peer(cmd, image) as flags:
        simulated = check(cmd, inputs, image, flags)
    require(native["build"] == simulated["build"], "Different proxy candidate")
    native["checks"].extend(simulated["checks"])
    return native


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--browser", action="store_true")
    matrix_option(parser)
    args = parser.parse_args()
    print(json.dumps(run(args), sort_keys=True))


if __name__ == "__main__":
    main()
