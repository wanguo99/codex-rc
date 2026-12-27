"""F01-045 / H101. Exercise the byte boundary on a real disposable SFTP subtree."""

import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile
from urllib.parse import quote
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, db_snapshot, private_environment, start_python, start_rust
from rust_fixture import ENROLL, PIN_SETTING, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost
from test_rust_limits import error

CAP = 4096
NAME = "合成 sample.bin"


async def exercise(actor, host, db, rust):
    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
    base = f"targets/{link['targetId']}/threads/{SAVED}"
    epoch = link["connectionEpoch"]
    receipt = success(
        await actor.post(base + "/resume", json=dict(connectionEpoch=epoch, operationId=str(uuid4())))
    )
    check(receipt["state"] == "confirmed", "attached fixture")
    directory = host.file_root / "workspace"
    before = set(directory.iterdir())
    target = directory / NAME
    data = bytes(range(256)) * 16
    assert len(data) == CAP
    count = db_snapshot(db)["operations"]

    async def upload(content):
        return await actor.post(
            base + "/project-files",
            params=dict(connectionEpoch=epoch),
            headers={"Content-Type": "application/octet-stream", "X-RC-File-Name": quote(NAME)},
            content=content,
        )

    error(await upload(data + b"x"), 413, "HTTP_413", "oversize before SFTP")
    check(set(directory.iterdir()) == before, "oversize upload created a file")
    result = await upload(data)
    if rust:
        error(result, 422, "NOT_IMPLEMENTED", "known upload gap", "before_dispatch", "correct")
        check(set(directory.iterdir()) == before, "unexpected placeholder upload")
    else:
        check(
            result.status_code == 201 and success(result) == dict(name=NAME, size=CAP),
            ("reference ceiling", result.status_code),
        )
        check(target.read_bytes() == data and target.stat().st_mode & 0o777 == 0o600, "private SFTP payload")
        check((await upload(data[::-1])).status_code == 409, "existing file must survive")
        check(
            target.read_bytes() == data and set(directory.iterdir()) == before | {target},
            "no overwrite or partial",
        )
    check(
        db_snapshot(db)["operations"] == count and not host.calls("turn/start"),
        "upload must not create a turn",
    )
    print(
        "PASS",
        "Rust" if rust else "Python",
        "H101 at bound",
        result.status_code,
        "over bound 413",
        flush=True,
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with IntentHost(root).listen() as host:
        host.loaded.clear()
        host.saved = {SAVED}
        host.running = False
        host.pending = None
        if binary:
            profile = root / "test.toml"
            profile.write_text(
                f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\nmax_project_file_bytes={CAP}\n"
            )
            profile.chmod(0o600)
            service = start_rust(root, port, binary)
        else:
            service = start_python(root, port, dist, message_limits=dict(project_file_bytes=CAP))
        with service as (initial, cert, path):
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                await exercise(actor, host, path, binary is not None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
