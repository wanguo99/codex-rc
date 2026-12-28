"""F07-018. Cancel a disconnect, replace the live target, then submit the stale dialog."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login, success
from test_rust_accounts import rotate
from test_rust_control import ControlFixture


from test_rust_target_browser import browser


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with ControlFixture(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                await browser(
                    dist,
                    url=url,
                    staleDisconnect=True,
                    password=password,
                    ssh=host.enrollment(),
                    fingerprint=host.key.get_fingerprint(),
                )
                rows = success(await actor.get("targets"))["items"]
                check(len(rows) == 1 and rows[0]["connectionState"] == "offline", "final owner state")
                check(
                    db.execute(
                        "SELECT count(*) FROM connection_attempts WHERE error_code='manual_disconnect'"
                    ).fetchone()
                    == (2,),
                    "only the two current epochs were stopped",
                )
                check(
                    len(host.auth) == 2
                    and not host.calls("thread/resume")
                    and not host.responses
                    and not host.unexpected,
                    "native effects",
                )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Chromium cancel, stale epoch rejected, fresh confirmation offline",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
