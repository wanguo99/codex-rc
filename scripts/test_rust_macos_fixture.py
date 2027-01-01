"""Rust macOS extension, simulated SSH accounts in an unpublished internal network."""

import argparse
import asyncio
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from test_rust_windows_fixture import WORK, run


async def endpoint():
    from rust_proxy_host import Endpoint

    os.umask(0o077)
    (WORK / "secret").write_text(secrets.token_urlsafe(32))
    (WORK / "actions").touch()
    host = Endpoint("macos")
    host.running.add("alpha")
    async with AsyncExitStack() as stack:
        info = await host.serve(stack)
        for fixture in host.users.values():
            fixture.pending = None
            fixture.running = False
            fixture.loaded.clear()
        (WORK / "ready").write_text(json.dumps(info))
        while not (WORK / "done").exists():
            await asyncio.sleep(0.1)


async def compare():
    from rust_cli import free_port
    from rust_contract import finish
    from rust_diff import check, private_environment, start_rust
    from rust_fixture import login, success
    from test_rust_accounts import rotate

    address = (WORK / "address").read_text()
    info = json.loads((WORK / "ready").read_text())
    secret = (WORK / "secret").read_text()
    ssh = {"address": address, "port": info["port"]}

    def body(name, *, stock=False):
        return {
            **ssh,
            "label": "Mac fixture",
            "linuxUser" if stock else "macosUser": name,
            "credential": dict(operationId=str(uuid4()), method="password", password=secret, remember=True),
        }

    with tempfile.TemporaryDirectory() as directory, private_environment(Path(directory)):
        root = Path(directory)
        port = free_port()
        pin = root / "mac"
        pin.write_text(f"[{address}]:{info['port']} {info['pin']}\n")
        pin.chmod(0o600)
        cfg = root / "test.toml"
        cfg.write_text(
            f"port={port}\nconfig_dir='state'\nssh_direct_only=true\nmacos_ssh_known_hosts='mac'\n"
        )
        cfg.chmod(0o600)
        with start_rust(root, port, Path("/bin/codex-rc")) as (initial, cert, _):
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                host = success(await owner.post("ssh-host-check", json=dict(ssh, linuxUser="alpha")))
                check(host["sshPlatform"] == "macos" and not host.get("confirmationId"), "configured Mac")
                targets = []
                for route, params in (
                    ("enroll-macos-ssh", body("alpha")),
                    ("enroll-ssh", body("bravo", stock=True)),
                ):
                    response = await owner.post(route, json=params)
                    target = success(response)
                    check(
                        response.status_code == 201
                        and target["state"] == "online"
                        and target["binding"]["sshPlatform"] == "macos"
                        and target["binding"]["socketPath"] == "macos-default"
                        and secret not in response.text,
                        "Mac admission and fixed default",
                    )
                    targets.append(target)
                refused = await owner.post("enroll-macos-ssh", json=body("charlie"))
                check(refused.status_code == 409 and secret not in refused.text, "unknown probe")
                duplicate = await owner.post("enroll-ssh", json=body("alpha", stock=True))
                check(duplicate.status_code == 409, "no alias enrollment")
                rows = success(await owner.get("targets"))["items"]
                check(len(rows) == 2 and len({t["targetId"] for t in targets}) == 2, "account isolation")
                left, right = targets
                success(
                    await owner.post(
                        f"targets/{left['targetId']}/disconnect",
                        json=dict(connectionEpoch=left["connectionEpoch"]),
                    )
                )
                check(
                    success(await owner.get(f"targets/{right['targetId']}/status"))["state"] == "online",
                    "peer retained",
                )
        expected = [
            f"macos {name} {action}"
            for name, actions in (
                ("alpha", "auth proxy"),
                ("bravo", "auth proxy probe start proxy"),
                ("charlie", "auth proxy probe"),
            )
            for action in actions.split()
        ]
        check((WORK / "actions").read_text().splitlines() == expected, "fixed proxies, missing-only startup")
        finish()
        print(
            "PASS Rust macOS extension: pre-pinned stock and dedicated routes, distinct accounts and one start"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    run(args.binary.resolve(strict=True), args.dist.resolve(strict=True), macos=True)
