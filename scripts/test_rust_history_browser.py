"""P0-08 W21-008. Switch away from an outstanding operation-history read."""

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
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_delivery import Delivery, message


class HistoryHost(Delivery):
    def meta(self, thread):
        return super().meta(thread) | {"name": "Review fixture " + str(self.threads.index(thread))}

    async def rpc(self, ws, method, params):
        if method == "thread/items/list":
            return {"data": []}
        return await super().rpc(ws, method, params)


async def browser(dist, **params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_history_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
        env=dict(os.environ, NODE_PATH=str(dist.parent / "node_modules")),
    )
    try:
        await asyncio.wait_for(proc.communicate(json.dumps(params).encode()), timeout=70)
        check(proc.returncode == 0, "Chromium history scope")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with HistoryHost(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                target = Target(
                    actor, host, db, success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
                )
                check(success(await target.resume(1, target.body()))["state"] == "confirmed", "peer ready")
                _, body, _ = await message(target, 0, "malformed")
                before = dict(target.row(body))
                await browser(
                    dist, url=url, password=password, thread=host.threads[0], operation=body["operationId"]
                )
                check(dict(target.row(body)) == before, "unchanged receipt")
                check(len(host.calls("turn/start")) == 1 and not host.calls("turn/steer"), "no redispatch")
    print(
        "PASS", "Rust" if binary else "Python", "Chromium history cancellation and scope change", flush=True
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
