"""F05-037. Verify a single disposable peer's fingerprint without user authentication."""

import argparse
import asyncio
from contextlib import closing
from ipaddress import IPv4Address
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID

from test_rust_windows_fixture import WORK, run, service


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
    (WORK / "secret").touch()

    def report(event):
        with events.open("a") as log:
            log.write(event + "\n")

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    run(args.binary.resolve(strict=True), args.dist.resolve(strict=True), first_use=True)
