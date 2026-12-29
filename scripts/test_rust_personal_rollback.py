"""P5-08. Real v7 -> v8 upgrade and recovery from an offline v7 fixture copy."""

import argparse
import asyncio
from pathlib import Path
import shutil
import stat
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_rust
from rust_fixture import login, success
from test_rust_appearance_panel import connect, full, personal
from test_rust_installed import entries
from test_rust_release_rollback import rollback_indexes
from test_rust_workspace_frames import profile


def version(path):
    check(stat.S_IMODE(path.stat().st_mode) == 0o600, "private file")
    with connect(path) as db:
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "references")
        return db.execute("PRAGMA user_version").fetchone()[0]


async def run(root, previous, binary, dist, previous_dist=None):
    old_index, current_index = rollback_indexes(dist, previous_dist)
    working = root / "upgrade"
    working.mkdir(mode=0o700)
    (working / "known_hosts").touch(mode=0o600)
    port = free_port()
    check(port not in (7002, 8001), "reserved")
    async with profile(working, previous, None, port) as (owner, password, url, state, central):
        certificate = (state / "tls.crt").read_bytes()
        entries(state, port, old_index)
        initial = full(0)
        for key in ("chatButtons", "chatSwipeLeft"):
            del initial["settings"][key]
        old = success(await owner.put("appearance", json=initial))
    path = personal(central)
    check(version(path) == 7 and version(central) == 25, "actual v7 baseline")
    check(path.stat().st_ino != central.stat().st_ino, "personal DB independent from central")
    backup = root / "before"
    shutil.copytree(working, backup)
    raw = (backup / "state" / path.name).read_bytes()
    with start_rust(working, port, binary) as (issued, cert, _):
        check(not issued, "no bootstrap on upgrade")
        check(cert.read_bytes() == certificate, "upgrade changed TLS identity")
        entries(cert.parent, port, current_index)
        async with login(url, state, password) as owner:
            current = success(await owner.get("appearance"))
            settings = old["settings"] | dict(
                chatSwipeLeft="plan", chatButtons=["plan", "terminal", "planMode"]
            )
            check(current == dict(revision=1, settings=settings), "v7 retained with defaults")
            saved = success(await owner.put("appearance", json=full(1)))
            check(saved["settings"]["chatButtons"] == [], "post-upgrade write")
    check(version(path) == 8 and version(central) == 25, "v8 independent of central")
    upgraded = path.read_bytes()
    proc = await asyncio.create_subprocess_exec(
        str(previous),
        "-c",
        str(working / "test.toml"),
        "--check",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    check(await asyncio.wait_for(proc.wait(), 15) != 0, "v7 preflight refuses v8")
    check(path.read_bytes() == upgraded, "downgrade attempt left v8 intact")
    restored = root / "restored"
    shutil.copytree(backup, restored)
    with start_rust(restored, port, previous) as (issued, cert, restored_db):
        check(not issued, "no bootstrap on rollback")
        check(cert.read_bytes() == certificate, "rollback changed TLS identity")
        entries(cert.parent, port, old_index)
        async with login(url, cert.parent, password) as owner:
            check(success(await owner.get("appearance")) == old, "restored layout, revision and mutes")
    check(version(personal(restored_db)) == 7 and version(restored_db) == 25, "v7 recovered")
    check(path.read_bytes() == upgraded, "current state untouched")
    check((backup / "state" / path.name).read_bytes() == raw, "offline snapshot untouched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument(
        "--previous-dist", type=Path, help="old Web dist, defaults to --dist for identical builds"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(
            run(
                Path(tmp),
                args.previous.resolve(strict=True),
                args.binary.resolve(strict=True),
                args.dist.resolve(strict=True),
                args.previous_dist,
            )
        )
    print("PASS Rust v7 upgrade, refusal and isolated snapshot rollback with matching HTTPS pages")
    finish()
