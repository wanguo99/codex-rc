"""P0-02C. Stock workbench invitation delivery across a browser identity change."""

import argparse
import asyncio
import json
from pathlib import Path
import secrets
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login, success
from test_rust_accounts import TICKETS, USERS, rotate


async def browser(url, password, alternate):
    process = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_late_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        data = json.dumps({"url": url, "password": password, "alternate": alternate}).encode()
        stage, _ = await asyncio.wait_for(process.communicate(data), timeout=90)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    check(process.returncode == 0, "browser probe " + stage.decode().strip())


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    if binary:
        profile = root / "test.toml"
        profile.write_text(f"port={port}\nconfig_dir='state'\n")
        profile.chmod(0o600)
        service = start_rust(root, port, binary)
    else:
        service = start_python(root, port, dist)
    password, initial, alternate = [secrets.token_urlsafe(24) for _ in range(3)]
    with service as (bootstrap, cert, _):
        async with login(url, cert.parent, bootstrap) as actor:
            await rotate(actor, bootstrap, password)
            success(
                await actor.post(
                    USERS, json={"username": "alternate", "platformRole": "admin", "password": initial}
                )
            )
            async with login(url, cert.parent, initial, "alternate") as peer:
                await rotate(peer, initial, alternate)
                await browser(url, password, alternate)
                tickets = success(await actor.get(TICKETS))["items"]
                check(
                    sorted(t["username"] for t in tickets)
                    == ["close", "early", "late-logout", "late-switch", "timeout"],
                    "one issuance per submission",
                )
                check(all("code" not in t for t in tickets), "private readback")
                check(success(await peer.get(TICKETS))["items"] == [], "other administrator")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Chromium delivery, hide, close, timeout, logout and account switch",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
