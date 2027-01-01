"""P0-07/08. Verify personal recovery in stock Chromium on isolated local services."""

import argparse
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login
from test_rust_accounts import rotate


async def browser(dist, url, password):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_recovery_browser.mjs")),
        env=dict(os.environ, NODE_PATH=str(dist.parent / "node_modules")),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        # Only the disposable administrator's password passes over stdin.
        # The browser generates and discards all worker credentials locally.
        result, _ = await asyncio.wait_for(
            proc.communicate(json.dumps(dict(url=url, password=password)).encode()), 100
        )
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    check(proc.returncode == 0, ("Chromium stage", result.decode().strip()))


def verify_rows(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        user = db.execute(
            "SELECT id FROM users WHERE username='fixture-recover' AND platform_role='user'"
        ).fetchone()
        check(user and db.execute("SELECT count(*) FROM users").fetchone() == (2,), "two isolated users")
        check(not db.execute("SELECT 1 FROM account_recovery WHERE user_id=?", user).fetchone(), "consumed")
        check(
            not db.execute("SELECT 1 FROM web_sessions WHERE user_id=?", user).fetchone(), "no member login"
        )
        check(
            db.execute("SELECT count(*), count(revoked_at) FROM devices WHERE user_id=?", user).fetchone()
            == (3, 3),
            "three explicit member devices, all retired",
        )
        check(
            db.execute(
                "SELECT count(*) FROM audit WHERE object_id=? AND action='account.recovery.reset' "
                "AND outcome='success' AND user_id IS NULL",
                user,
            ).fetchone()
            == (2,),
            "two anonymous resets",
        )
        check(not db.execute("SELECT 1 FROM targets").fetchone(), "no native targets")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    if binary:
        profile = root / "test.toml"
        profile.write_text(
            f"port={port}\nconfig_dir='state'\nssh_direct_only=true\npublic_registration=true\n"
        )
        profile.chmod(0o600)
        server = start_rust(root, port, binary)
    else:
        server = start_python(root, port, dist, public_registration=True)
    with server as (initial, cert, path):
        password = secrets.token_urlsafe(24)
        async with login(url, cert.parent, initial) as admin:
            await rotate(admin, initial, password)
        await browser(dist, url, password)
        verify_rows(path)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Chromium recovery, device retirement and profile switch",
        flush=True,
    )
    print("PASS synthetic only: browser fallback for omitted capabilities", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
