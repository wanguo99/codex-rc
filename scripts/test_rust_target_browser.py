"""F05. Original browser enrollment, refresh, live rename and confirmed removal."""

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
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login, success
from test_rust_accounts import rotate
from test_rust_control import ControlFixture


async def browser(dist, **params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_target_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
        env=dict(os.environ, NODE_PATH=str(dist.parent / "node_modules")),
    )
    try:
        await asyncio.wait_for(proc.communicate(json.dumps(params).encode()), timeout=70)
        check(proc.returncode == 0, "Chromium connection panel")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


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
                    password=password,
                    ssh=host.enrollment(),
                    fingerprint=host.key.get_fingerprint(),
                )
                check(not success(await actor.get("targets"))["items"], "target remained visible")
                check(not db.execute("SELECT 1 FROM target_passwords").fetchone(), "credential retained")
                check(db.execute("SELECT status FROM targets").fetchall() == [("disabled",)], "target state")
                check(
                    len(host.auth) == 1
                    and not host.calls("thread/resume")
                    and not host.responses
                    and not host.unexpected,
                    "native effects",
                )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Chromium enrollment, refresh, view, rename, cancel and remove",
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
