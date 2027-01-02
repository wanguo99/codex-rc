"""F01-045 / INT-055. H086 directory selection and H101 uploads on a disposable SFTP subtree."""

import argparse
import asyncio
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

import asyncssh
import httpx

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, db_snapshot, private_environment, start_python, start_rust
from rust_fixture import ENROLL, PIN_SETTING, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost
from test_rust_limits import error

CAP = 4096
NAME = "合成 sample.bin"
VERSION_HEADER = "X-RC-Project-Directory-Version"
CHANGED = "PROJECT_DIRECTORY_CHANGED"
CHANGED_DETAIL = "工程目录已变化或不可用，请核对目录后重新选择文件。"
UNCONFIRMED = "工程文件上传未确认，请核对目标目录后重试。"


class ProjectHost(IntentHost):
    def __init__(self, root):
        super().__init__(root)
        self.changed = False
        self.reviews = []

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.restricted:
            row["cwd"] = self.restricted[thread]
        return row

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        # Only the native upload review sees this move. Discovery includes child
        # threads and must keep serving the original control snapshot.
        if (
            method == "thread/list"
            and params.get("includedThreadIds") == [SAVED]
            and not params.get("useStateDbOnly")
            and "subAgentThreadSpawn" not in params.get("sourceKinds", ())
        ):
            for row in result["data"]:
                if self.changed:
                    row["cwd"] = "/outside"
                self.reviews.append(row["cwd"])
        return result


@dataclass(frozen=True)
class Project:
    client: httpx.AsyncClient
    target: str
    epoch: str
    thread: str = SAVED

    @property
    def base(self):
        return f"targets/{self.target}/threads/{self.thread}"

    async def control(self):
        response = await self.client.get(self.base + "/control")
        check(response.status_code == 200, ("control", response.status_code))
        view = success(response)
        row = view["thread"]
        check(
            (view["targetId"], view["epoch"], row["id"]) == (self.target, self.epoch, self.thread),
            "directory selection changed scope",
        )
        return row, view.get("projectDirectoryVersion")

    async def select(self, cwd="/workspace"):
        row, version = await self.control()
        check(row["attached"] and row["cwd"] == cwd, "selection must match the attached directory")
        check(isinstance(version, str) and re.fullmatch("[0-9a-f]{64}", version), "directory version")
        return version

    def request(self, content, *versions, name=NAME, **extra):
        # Never refresh H086 on send. Preserve repeated headers on the wire.
        headers = {"Content-Type": "application/octet-stream", "X-RC-File-Name": quote(name)} | extra
        return self.client.build_request(
            "POST",
            self.base + "/project-files",
            params=dict(connectionEpoch=self.epoch),
            headers=[*headers.items(), *((VERSION_HEADER, v) for v in versions)],
            content=content,
        )

    async def upload(self, content, *versions, **extra):
        return await self.client.send(self.request(content, *versions, **extra))


def changed(reply, label):
    error(reply, 409, CHANGED, label)
    check("/outside" not in reply.text and "/workspace" not in reply.text, "directory disclosed")


def published(reply, name, content, version):
    check(
        reply.status_code == 201
        and success(reply) == dict(name=name, size=len(content), projectDirectoryVersion=version),
        ("project receipt", name, reply.status_code),
    )


@contextmanager
def no_open():
    with patch.object(
        asyncssh.SFTPServer, "open", side_effect=asyncssh.SFTPFailure("unexpected open")
    ) as opened:
        yield
        opened.assert_not_called()


async def target_boundaries(project, second):
    client = project.client
    link = success(await client.post(ENROLL, json=dict(second.enrollment(False), label="Second")))
    other = Project(client, link["targetId"], link["connectionEpoch"])
    check(other.target != project.target and other.thread == project.thread, "same thread on two targets")
    request = dict(connectionEpoch=other.epoch, operationId=str(uuid4()))
    check(success(await client.post(other.base + "/resume", json=request))["state"] == "confirmed", "resume")
    selected, foreign = await project.select(), await other.select()
    check(selected != foreign, "shared selection across targets")
    with no_open():
        changed(await other.upload(b"wrong target", selected), "same thread on second target")
        changed(await project.upload(b"wrong target", foreign), "same thread on first target")
        # A label edit advances the binding revision without replacing the SSH connection.
        update = dict(expectedRevision=1, label="Updated")
        view = success(await client.patch(f"targets/{project.target}", json=update))
        check(view["configRevision"] == 2, "unchanged target revision")
        check(await project.select() != selected, "selection survived a target revision change")
        changed(await project.upload(b"old revision", selected), "retired target revision")
    check(await other.select() == foreign, "unrelated target selection invalidated")
    check(not any(p.is_file() for p in second.file_root.rglob("*")), "cross-target upload")


async def selection_boundaries(project, peer, host, data):
    directory = host.file_root / "workspace"
    outside = host.file_root / "outside"
    before = set(directory.iterdir())

    def clean():
        check(set(directory.iterdir()) == before and not list(outside.iterdir()), "stale upload left files")

    selected = await project.select()
    check(await project.select() == selected, "stable directory version")
    other = await peer.select()
    check(other != selected, "directory version must be device specific")
    with no_open():
        for versions in ((), ("",), ("bad",), ("a" * 65,), ("A" * 64,), ("g" * 64,), (selected, selected)):
            reply = await project.upload(data, *versions)
            error(reply, 422, "PROJECT_DIRECTORY_VERSION_REQUIRED", "missing, malformed or duplicate version")
        changed(await project.upload(data, "0" * 64), "unknown directory version")
        changed(await peer.upload(data, selected), "owner selection on peer")
        changed(await project.upload(data, other), "peer selection on owner")

        # H086 still shows the chosen directory. Only the native review can see the move.
        mark = len(host.reviews)
        host.changed = True
        try:
            changed(await project.upload(data, selected), "changed native directory before open")
        finally:
            host.changed = False
        check("/outside" in host.reviews[mark:], "missing pre-transfer native review")
        changed(await project.upload(data, selected), "native return revived old selection")
    clean()
    fresh = await project.select()
    check(fresh != selected, "native move must retire the old selection")

    # Wait for the actual SFTP write before changing the final native review.
    mark = len(host.reviews)
    started = asyncio.Event()
    original_write = asyncssh.SFTPServer.write
    received = bytearray()

    def write(server, file, offset, chunk):
        result = original_write(server, file, offset, chunk)
        received.extend(chunk)
        started.set()
        return result

    async def moving_body():
        yield data[:128]
        await asyncio.wait_for(started.wait(), 5)
        parts = list(directory.glob(".codex-rc-upload-*.part"))
        check(len(parts) == 1 and set(directory.iterdir()) == before | set(parts), "private staging file")
        check("/workspace" in host.reviews[mark:], "missing native review before staging")
        host.changed = True
        yield data[128:]

    try:
        with (
            patch.object(asyncssh.SFTPServer, "write", write),
            patch.object(
                asyncssh.SFTPServer, "rename", side_effect=asyncssh.SFTPFailure("publish")
            ) as rename,
        ):
            reply = await project.upload(moving_body(), fresh, **{"Content-Length": str(len(data))})
            changed(reply, "changed native directory before publication")
            rename.assert_not_called()
    finally:
        host.changed = False
    check(received == data and "/outside" in host.reviews[mark:], "missing post-transfer native review")
    clean()
    with no_open():
        changed(await project.upload(data, fresh), "publication failure revived old selection")
    clean()
    restored = await project.select()
    check(restored not in (selected, fresh), "reselect after publication failure")
    return restored


async def observed_moves(project, host, selected, data):
    directory = host.file_root / "workspace"
    outside = host.file_root / "outside"
    expected = {directory / NAME: data}

    def stored():
        files = (set(directory.iterdir()) - {directory / "example"}) | set(outside.iterdir())
        check(files == expected.keys(), "wrong destination or staging artifacts")
        check(
            all(not path.is_symlink() and path.read_bytes() == content for path, content in expected.items()),
            "published bytes changed",
        )

    async def save(folder, name, content, version):
        published(await project.upload(content, version, name=name), name, content, version)
        expected[folder / name] = content
        stored()

    async def move(cwd):
        host.cwd = cwd
        # This HTTP-only fixture has no workbench supervising thread/started.
        # Scan the loaded thread explicitly before reading its H086 snapshot.
        async with asyncio.timeout(5):
            before = len(host.calls("thread/read"))
            scan = success(await project.client.post(f"targets/{project.target}/scan"))
            check(
                (scan["targetId"], scan["epoch"]) == (project.target, project.epoch)
                and scan["total"] == 1
                and scan["unreadable"] == 0,
                "directory refresh lost the attached thread or changed scope",
            )
            reads = host.calls("thread/read")[before:]
            check(
                any(p["threadId"] == project.thread for p in reads), "directory refresh skipped native read"
            )
            observed = await project.select(cwd)
            check(await project.select(cwd) == observed, "unstable directory snapshot after move")
            return observed

    # A later control read can only confirm the original choice for the next file.
    for name, content in (("first.bin", b"first"), ("second.bin", b"second")):
        check(await project.select() == selected, "selection changed between stable files")
        await save(directory, name, content, selected)

    # Hold the complete request across the move, including the chosen version.
    pending = project.request(b"old", selected, name="next.bin")
    moved = await move("/outside")
    check(moved != selected, "new directory reused the original version")
    with no_open():
        changed(await project.client.send(pending), "late upload after directory move")
    stored()
    await save(outside, "next.bin", b"explicitly reselected", moved)

    returned = await move("/workspace")
    check(returned not in (selected, moved), "returning to the original path revived an old version")
    with no_open():
        for stale in (selected, moved):
            changed(await project.upload(b"old", stale, name="last.bin"), "stale selection after return")
            stored()
    await save(directory, "last.bin", b"new selection", returned)
    return returned


async def exercise(actor, host, db, rust, peer, second):
    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
    epoch = link["connectionEpoch"]
    project = Project(actor, link["targetId"], epoch)
    other = replace(project, client=peer)
    row, version = await project.control()
    check(not row["attached"] and version is None, "history must not offer an upload version")
    receipt = success(
        await actor.post(project.base + "/resume", json=dict(connectionEpoch=epoch, operationId=str(uuid4())))
    )
    check(receipt["state"] == "confirmed", "attached fixture")
    await target_boundaries(project, second)
    directory = host.file_root / "workspace"
    outside = host.file_root / "outside"
    outside.mkdir()
    before = set(directory.iterdir())
    target = directory / NAME
    data = bytes(range(256)) * 16
    assert len(data) == CAP
    count = db_snapshot(db)["operations"]
    selected = await selection_boundaries(project, other, host, data)

    async def upload(content, **extra):
        return await project.upload(content, selected, **extra)

    error(await upload(data + b"x"), 413, "HTTP_413", "oversize before SFTP")
    check(set(directory.iterdir()) == before, "oversize upload created a file")
    error(await upload(data, **{"X-RC-Device": str(uuid4())}), 401, "HTTP_401", "device")
    error(await upload(data, **{"Content-Type": "text/plain"}), 400, "HTTP_400", "content type")
    for name in ("%FF", "%GH", "..%2Fa", "a%5Cb", "a%00", "lpt1.txt", ".ssh", "x%3Ay", "x" * 256):
        error(await upload(data, **{"X-RC-File-Name": name}), 422, "HTTP_422", "invalid name")
    for method in ("realpath", "lstat"):
        for problem, status, detail in [
            (asyncssh.SFTPPermissionDenied, 403, "SSH 用户无权写入此工程目录。"),
            (asyncssh.SFTPNoSuchFile, 409, CHANGED_DETAIL),
            (asyncssh.SFTPOpUnsupported, 409, "目标 SSH 服务不支持 SFTP 工程上传。"),
            (asyncssh.SFTPFailure, 503, UNCONFIRMED),
        ]:

            def fault(server, path, *args, exc=problem, original=getattr(asyncssh.SFTPServer, method)):
                if path == b"/workspace":
                    raise exc("synthetic private reason")
                return original(server, path, *args)

            with patch.object(asyncssh.SFTPServer, method, fault):
                reply = await upload(data)
            code = CHANGED if problem is asyncssh.SFTPNoSuchFile else f"HTTP_{status}"
            error(reply, status, code, (method, problem.__name__), detail=detail)
            check(
                "synthetic private reason" not in reply.text and set(directory.iterdir()) == before,
                "fault changed directory or exposed diagnostic",
            )
            if code == CHANGED:
                selected = await project.select()
    (directory / "linked").symlink_to("../outside/out")
    error(await upload(data, **{"X-RC-File-Name": "linked"}), 409, "HTTP_409", "dangling symlink")
    (directory / "linked").unlink()
    check(not list(outside.iterdir()), "linked target changed")
    original = host.file_root / "original"
    directory.rename(original)
    try:
        directory.symlink_to("outside", target_is_directory=True)
        changed(await upload(data), "linked work directory")
    finally:
        if directory.is_symlink():
            directory.unlink()
        original.rename(directory)
    check(not list(outside.iterdir()) and set(directory.iterdir()) == before, "stale upload escaped")
    selected = await project.select()
    original_open = asyncssh.SFTPServer.open
    original_write = asyncssh.SFTPServer.write

    def full(server, file, offset, chunk):
        raise asyncssh.SFTPFailure("synthetic disk full")

    with patch.object(asyncssh.SFTPServer, "write", full):
        response = await upload(data)
        error(response, 503, "HTTP_503", "disk full", detail=UNCONFIRMED)
        check(set(directory.iterdir()) == before, "disk failure left a file")

    def change_grant(before, after):
        with closing(sqlite3.connect(db.as_uri() + "?mode=rw", uri=True)) as conn, conn:
            changed = conn.execute(
                "UPDATE target_grants SET role=? WHERE target_id=? AND role=?",
                (after, project.target, before),
            )
            check(changed.rowcount == 1, "one disposable target grant")

    async def interrupted(case):
        short = case == "short"
        seen = asyncio.Event()
        offsets = []

        def write(server, file, offset, chunk):
            offsets.append(offset)
            seen.set()
            return original_write(server, file, offset, chunk[:-1] if short and not offset else chunk)

        async def split():
            yield data[:128]
            await asyncio.wait_for(seen.wait(), 5)
            if case == "device":
                success(await peer.post("auth/logout"))
                await asyncio.sleep(2.1)
            elif case == "grant":
                await asyncio.sleep(2.1)
                change_grant("owner", "read")
            yield data[128:]

        sender = project if short else other
        version = selected if short else await other.select()
        with patch.object(asyncssh.SFTPServer, "write", write):
            response = await sender.upload(split(), version, **{"Content-Length": str(len(data))})
        # A new upload cannot see a restricted target. This one already wrote a block.
        if case == "grant":
            change_grant("read", "owner")
        if short:
            error(response, 503, "HTTP_503", "short write", detail=UNCONFIRMED)
        else:
            error(response, 403, "HTTP_403", case, detail="授权已变化，请重新登录。")
        check(offsets == [0] and set(directory.iterdir()) == before, (case, response.status_code, offsets))

    if rust:
        await interrupted("short")
    await interrupted("grant")
    await interrupted("device")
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
    published(result, NAME, data, selected)
    check(target.read_bytes() == data and target.stat().st_mode & 0o777 == 0o600, "private SFTP payload")
    error(await upload(data[::-1]), 409, "HTTP_409", "existing file must survive")
    check(
        target.read_bytes() == data and set(directory.iterdir()) == before | {target},
        "no overwrite or partial",
    )
    selected = await observed_moves(project, host, selected, data)
    check(
        db_snapshot(db)["operations"] == count
        and not host.calls("turn/start")
        and not host.calls("turn/steer"),
        "upload must not create a turn",
    )
    for thread, cwd in host.restricted.items():
        parent = host.file_root / cwd.lstrip("/")
        parent.mkdir(parents=True)
        protected = replace(project, thread=thread)
        request = dict(connectionEpoch=epoch, operationId=str(uuid4()))
        check(
            success(await actor.post(protected.base + "/resume", json=request))["state"] == "confirmed",
            "attach protected cwd",
        )
        row, version = await protected.control()
        check(row["attached"] and row["cwd"] == cwd and version is None, "protected cwd offered a version")
        with no_open():
            changed(await protected.upload(data, selected), "protected cwd")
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
    async with ProjectHost(root).listen() as host, ProjectHost(root / "second").listen() as second:
        with (root / "known_hosts").open("ab") as pins:
            pins.write((second.root / "known_hosts").read_bytes())
        second.loaded.clear()
        second.restricted = {}
        second.saved = {SAVED}
        second.running = False
        second.pending = None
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
                    await exercise(actor, host, path, binary is not None, peer, second)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
