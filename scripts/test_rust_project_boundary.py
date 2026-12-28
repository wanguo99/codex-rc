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


class ProjectHost(IntentHost):
    changed = False

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if self.changed and method == "thread/list" and params.get("includedThreadIds") == [SAVED]:
            for row in result["data"]:
                row["cwd"] = "/outside"
        return result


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

    async def upload(content, **extra):
        return await actor.post(
            base + "/project-files",
            params=dict(connectionEpoch=epoch),
            headers={"Content-Type": "application/octet-stream", "X-RC-File-Name": quote(NAME)} | extra,
            content=content,
        )

    error(await upload(data + b"x"), 413, "HTTP_413", "oversize before SFTP")
    check(set(directory.iterdir()) == before, "oversize upload created a file")
    error(await upload(data, **{"X-RC-Device": str(uuid4())}), 401, "HTTP_401", "device")
    error(await upload(data, **{"Content-Type": "text/plain"}), 400, "HTTP_400", "content type")
    for name in ("%FF", "%GH", "..%2Fa", "a%5Cb", "a%00", "lpt1.txt", ".ssh", "x%3Ay", "x" * 256):
        error(await upload(data, **{"X-RC-File-Name": name}), 422, "HTTP_422", "invalid name")
    outside = host.file_root / "outside"
    outside.mkdir()
    (directory / "linked").symlink_to("../outside/out")
    error(await upload(data, **{"X-RC-File-Name": "linked"}), 409, "HTTP_409", "dangling symlink")
    (directory / "linked").unlink()
    check(not list(outside.iterdir()), "linked target changed")
    host.changed = True
    error(await upload(data), 409, "HTTP_409", "changed native directory")
    host.changed = False
    original = host.file_root / "original"
    directory.rename(original)
    try:
        directory.symlink_to("outside", target_is_directory=True)
        error(await upload(data), 409, "HTTP_409", "linked work directory")
        directory.unlink()
    finally:
        original.rename(directory)
    check(not list(outside.iterdir()) and set(directory.iterdir()) == before, "stale upload escaped")
    result = await upload(data)
    check(
        result.status_code == 201 and success(result) == dict(name=NAME, size=CAP),
        ("project ceiling", result.status_code),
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
    async with ProjectHost(root).listen() as host:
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
