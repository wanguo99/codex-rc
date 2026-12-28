"""F01-045 / H101. Exercise the byte boundary on a real disposable SFTP subtree."""

import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

import asyncssh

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

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.restricted:
            row["cwd"] = self.restricted[thread]
        return row

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if self.changed and method == "thread/list" and params.get("includedThreadIds") == [SAVED]:
            for row in result["data"]:
                row["cwd"] = "/outside"
        return result


async def exercise(actor, host, db, rust, peer):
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

    async def upload(content, client=actor, **extra):
        return await client.post(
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
    for method in ("realpath", "lstat"):
        for problem, status, detail in [
            (asyncssh.SFTPPermissionDenied, 403, "SSH 用户无权写入此工程目录。"),
            (asyncssh.SFTPNoSuchFile, 409, "工程目录已不存在。"),
            (asyncssh.SFTPOpUnsupported, 409, "目标 SSH 服务不支持 SFTP 工程上传。"),
            (asyncssh.SFTPFailure, 503, "工程文件上传未确认，请核对目标目录后重试。"),
        ]:

            def fault(server, path, *args, exc=problem, original=getattr(asyncssh.SFTPServer, method)):
                if path == b"/workspace":
                    raise exc("synthetic private reason")
                return original(server, path, *args)

            with patch.object(asyncssh.SFTPServer, method, fault):
                reply = await upload(data)
            error(reply, status, f"HTTP_{status}", (method, problem.__name__), detail=detail)
            check(
                "synthetic private reason" not in reply.text and set(directory.iterdir()) == before,
                "fault changed directory or exposed diagnostic",
            )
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
    original_open = asyncssh.SFTPServer.open
    original_write = asyncssh.SFTPServer.write

    def full(server, file, offset, chunk):
        raise asyncssh.SFTPFailure("synthetic disk full")

    with patch.object(asyncssh.SFTPServer, "write", full):
        response = await upload(data)
        check(
            response.status_code == 503 and set(directory.iterdir()) == before,
            ("disk full", response.status_code),
        )

    async def interrupted(short):
        seen = asyncio.Event()
        offsets = []

        def write(server, file, offset, chunk):
            offsets.append(offset)
            seen.set()
            return original_write(server, file, offset, chunk[:-1] if short and not offset else chunk)

        async def split():
            yield data[:128]
            await asyncio.wait_for(seen.wait(), 5)
            if not short:
                success(await peer.post("auth/logout"))
                await asyncio.sleep(2.1)
            yield data[128:]

        with patch.object(asyncssh.SFTPServer, "write", write):
            response = await upload(split(), actor if short else peer, **{"Content-Length": str(len(data))})
        check(
            response.status_code == (503 if short or not rust else 403)
            and response.json()["code"] == ("HTTP_503" if short or not rust else "HTTP_403")
            and offsets == [0]
            and set(directory.iterdir()) == before,
            ("short write" if short else "revocation", response.status_code, offsets),
        )

    if rust:
        await interrupted(True)
    await interrupted(False)
    rename = asyncssh.SFTPServer.rename

    def race(server, source, dest):
        target.write_bytes(b"peer")
        return rename(server, source, dest)

    with patch.object(asyncssh.SFTPServer, "rename", race):
        error(await upload(data), 409, "HTTP_409", "late race")
    check(
        target.read_bytes() == b"peer" and set(directory.iterdir()) == before | {target},
        "overwritten peer or partial",
    )
    target.unlink()

    seen_write = asyncio.Event()

    def notify_write(server, file, offset, chunk):
        result = original_write(server, file, offset, chunk)
        seen_write.set()
        return result

    async def paused():
        yield data[:128]
        await asyncio.Event().wait()

    with patch.object(asyncssh.SFTPServer, "write", notify_write):
        task = asyncio.create_task(upload(paused(), **{"Content-Length": str(len(data))}))
        try:
            await asyncio.wait_for(seen_write.wait(), 8)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    for _ in range(100):
        if set(directory.iterdir()) == before:
            break
        await asyncio.sleep(0.05)
    check(set(directory.iterdir()) == before, "cancel retained a part or published a file")
    reached = asyncio.Event()
    release = asyncio.Event()
    collision = []

    async def exclusive(server, path, flags, attrs):
        check(path.startswith(b"/workspace/.codex-rc-upload-") and path.endswith(b".part"), "temporary")
        check(flags & asyncssh.FXF_EXCL and flags & asyncssh.FXF_CREAT, "SFTP exclusive creation")
        check(attrs.permissions & 0o777 == 0o600, "initial temporary mode")
        if not reached.is_set():
            reached.set()
            await release.wait()
            return original_open(server, path, flags, attrs)
        existing = directory / path.decode().split("/")[-1]
        existing.write_bytes(b"other owner")
        collision.append(existing)
        if len(collision) == 2:
            await asyncio.sleep(12)
        raise asyncssh.SFTPFailure("synthetic ambiguous open")

    with patch.object(asyncssh.SFTPServer, "open", exclusive):
        pending = asyncio.create_task(upload(data))
        try:
            await asyncio.wait_for(reached.wait(), 8)
            busy = await upload(data, **{"X-RC-File-Name": "second.bin"})
            check(busy.status_code == 429, ("same target concurrency", busy.status_code))
        finally:
            release.set()
            result = await pending
        failed = await upload(data, **{"X-RC-File-Name": "third.bin"})
        check(failed.status_code in (409, 503), ("ambiguous open", failed.status_code))
        check(len(collision) == 1 and collision[0].read_bytes() == b"other owner", "foreign file removed")
        timeout = await upload(data, **{"X-RC-File-Name": "timeout.bin"})
        check(timeout.status_code == 503, ("open timeout", timeout.status_code))
        check(len(collision) == 2 and collision[1].read_bytes() == b"other owner", "removed on timeout")
        for stale in collision:
            stale.unlink()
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
        db_snapshot(db)["operations"] == count
        and not host.calls("turn/start")
        and not host.calls("turn/steer"),
        "upload must not create a turn",
    )
    for thread, cwd in host.restricted.items():
        parent = host.file_root / cwd.lstrip("/")
        parent.mkdir(parents=True)
        base = f"targets/{link['targetId']}/threads/{thread}"
        request = dict(connectionEpoch=epoch, operationId=str(uuid4()))
        check(
            success(await actor.post(base + "/resume", json=request))["state"] == "confirmed",
            "attach protected cwd",
        )
        with patch.object(
            asyncssh.SFTPServer, "open", side_effect=asyncssh.SFTPFailure("unexpected open")
        ) as opened:
            error(await upload(data), 409, "HTTP_409", "protected cwd")
            opened.assert_not_called()
        check(not list(parent.iterdir()), "protected directory changed")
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
        host.restricted = {
            str(uuid4()): f"/fixture/{part}/inner" for part in (".Git", ".ſſh", ".CoDeX", ".CoDeX-Rc")
        }
        host.saved = {SAVED, *host.restricted}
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
                secret = secrets.token_urlsafe(24)
                await rotate(actor, initial, secret)
                async with login(url, cert.parent, secret) as peer:
                    await exercise(actor, host, path, binary is not None, peer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
