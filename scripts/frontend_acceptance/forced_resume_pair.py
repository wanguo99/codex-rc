"""W06-175. Only the fresh in-process or CLI fixture and its synthetic loopback targets."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
from unittest.mock import patch

from runtime_pair_targets import server
from rust_cli import start
from ssh_fixture import Target, enroll, login, probe, success, verify_host


NAME = "resume-fixture"


class Endpoint(Target):
    unavailable = False

    async def rpc(self, ws, method, params):
        if self.unavailable and method == "initialize":
            # Fail only the native handshake, after normal target authentication.
            await ws.close()
            return {}
        return await super().rpc(ws, method, params)


def require_reset(home, root, user):
    # Rust's public H014 is unavailable. The sole fixture-only change tightens
    # the password requirement for the new ordinary test account. No path,
    # identity, credentials or settings come from outside this test.
    path = home / "private" / "central.sqlite3"
    assert home.parent == Path(tempfile.gettempdir()).resolve()
    assert home.name.startswith("fe102-fr-") and home.is_dir() and home.stat().st_mode & 0o077 == 0
    assert root == home / "private" and path.resolve() == path and path.is_file()
    assert path.stat().st_uid == os.geteuid() and path.stat().st_nlink == 1
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)) as db, db:
        db.execute("BEGIN EXCLUSIVE")
        change = db.execute(
            "UPDATE users SET must_change_password=1 WHERE id=? AND username=? "
            "AND platform_role='user' AND enabled=1 AND must_change_password=0",
            (user, NAME),
        )
        assert change.rowcount == db.total_changes == 1


async def exercise(home, binary):
    async with AsyncExitStack() as fixtures:
        targets = {}
        for label in ("unavailable", "available", "manual"):
            targets[label] = await fixtures.enter_async_context(
                Endpoint(home / str(len(targets)), label).listen()
            )
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in targets.values()))
        pin.chmod(0o600)
        service = await fixtures.enter_async_context(AsyncExitStack())
        port, root, admin_password = await service.enter_async_context(server(home, pin, binary))
        url = f"https://127.0.0.1:{port}"
        initial = secrets.token_urlsafe(30)
        current = secrets.token_urlsafe(30)
        async with login(url, root, admin_password) as admin:
            record = success(await admin.post("admin/users", json={"username": NAME, "password": initial}))
            assert (
                record["username"] == NAME
                and record["platformRole"] == "user"
                and record["mustChangePassword"]
            )
            async with login(url, root, initial, user=NAME) as member:
                success(
                    await member.post(
                        "auth/password", json={"currentPassword": initial, "newPassword": current}
                    )
                )
                del member.headers["X-RC-Device"]
                identity = success(await member.get("auth/session"))
                assert identity["user"]["id"] == record["id"] and not identity["mustChangePassword"]
                member.headers["X-RC-Device"] = identity["deviceId"]
                known = {}
                for label, host in targets.items():
                    state = await enroll(member, host)
                    known[label] = {"id": state["targetId"], "generation": state["connectionEpoch"]}
                manual = known["manual"]
                result = success(
                    await member.post(
                        "targets/" + manual["id"] + "/disconnect",
                        json={"connectionEpoch": manual["generation"]},
                    )
                )
                assert result["state"] == "offline" and result["manuallyDisconnected"]
                success(await member.post("auth/logout", json={}))
            if not binary:
                current = secrets.token_urlsafe(30)
                reset = success(
                    await admin.post(
                        "admin/users/" + record["id"] + "/temporary-password", json={"password": current}
                    )
                )
                assert reset["accepted"]
        if binary:
            # The temporary Rust process has fully exited before opening its
            # private test database. Preserve password, permissions and pins.
            await service.aclose()
            require_reset(home, root, record["id"])
            with patch.dict(os.environ, {"HOME": str(home), "PATH": os.environ["PATH"]}, clear=True):
                bootstrap = fixtures.enter_context(start(binary, home / "fixture.toml"))
            assert not bootstrap
        assert all(host.auth == [(host.login, "password")] for host in targets.values())
        targets["unavailable"].unavailable = True
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            current,
            "forced_resume_pair.mjs",
            synthetic_ssh=known,
        )
        for label, host in targets.items():
            verify_host(host)
            if label == "unavailable":
                assert len(host.auth) >= 2 and set(host.auth) == {(host.login, "password")}
            else:
                assert host.auth == [(host.login, "password")] * (1 if label == "manual" else 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Requires assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    try:
        with tempfile.TemporaryDirectory(prefix="fe102-fr-") as directory:
            asyncio.run(exercise(Path(directory).resolve(), binary))
    except Exception as error:
        raise SystemExit(f"Isolated recovery check failed: {type(error).__name__}") from None
