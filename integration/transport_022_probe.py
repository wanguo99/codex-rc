"""Run the 022 B browser, synthetic SSH and actual executable in one private namespace."""

import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import asyncssh

sys.path.extend(["/lab/fe/scripts", "/lab/fe/scripts/frontend_acceptance"])
import decision_086_adapter as adapter
from decision_086_adapter import packaged, project
from rust_contract import finish
from rust_diff import check, db_snapshot, private_environment
from rust_fixture import ENROLL, success

EXPECTED = {"first.bin": b"A" * 11, "held.bin": b"B" * 131072}
PASSWORD = []


async def browser(config):
    process = await asyncio.create_subprocess_exec(
        "node",
        "/lab/transport_022_page.mjs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        raw, err = await asyncio.wait_for(process.communicate(json.dumps(config).encode()), 105)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    print("CLIENT", process.returncode, len(err), flush=True)
    check(raw, "missing browser observation")
    return json.loads(raw)


async def exercise(actor, host, db, rust, peer, second):
    check(not rust and len(PASSWORD) == 1, "wrong program")
    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
    view = project.Project(actor, link["targetId"], link["connectionEpoch"])
    args = dict(connectionEpoch=view.epoch, operationId=str(uuid4()))
    check(success(await actor.post(view.base + "/resume", json=args))["state"] == "confirmed", "resume")
    version = await view.select()
    root = host.file_root
    directory = root / "workspace"
    baseline = set(root.rglob("*"))
    original = {p: p.read_bytes() for p in baseline if p.is_file()}
    check(not any((directory / n).exists() for n in EXPECTED), "occupied destination")
    count = db_snapshot(db)["operations"]
    sftp = asyncssh.SFTPServer
    opened, written, renamed, closed = sftp.open, sftp.write, sftp.rename, sftp.exit
    handles, streams, publications, channels = {}, [], [], set()

    def opening(server, remote, flags, attrs):
        check(remote.startswith(b"/workspace/.codex-rc-upload-") and remote.endswith(b".part"), "staging")
        check(flags & asyncssh.FXF_EXCL and flags & asyncssh.FXF_CREAT, "exclusive")
        handle = opened(server, remote, flags, attrs)
        channels.add(server)
        handles[handle] = len(streams)
        streams.append([])
        return handle

    def writing(server, file, offset, data):
        length = written(server, file, offset, data)
        streams[handles[file]].append([offset, len(data), length])
        return length

    def publishing(server, old, new):
        name = new.decode().removeprefix("/workspace/")
        check(name in EXPECTED, "unplanned publication")
        result = renamed(server, old, new)
        path = directory / name
        publications.append((name, path.stat().st_ino, path.read_bytes() == EXPECTED[name]))
        return result

    def closing(server):
        channels.discard(server)
        return closed(server)

    with (
        patch.object(sftp, "open", opening),
        patch.object(sftp, "write", writing),
        patch.object(sftp, "rename", publishing),
        patch.object(sftp, "exit", closing),
    ):
        page = await browser(
            dict(
                port=actor.base_url.port,
                edge=edge,
                folder=str(db.parent),
                password=PASSWORD.pop(),
                base=view.base,
                epoch=view.epoch,
                thread=view.thread,
                version=version,
            )
        )
        check(not channels, "publication channel still open")
    added = set(root.rglob("*")) - baseline
    final = [directory / n for n in EXPECTED]
    exact = all(
        path.is_file() and not path.is_symlink() and path.read_bytes() == EXPECTED[path.name]
        for path in final
    )
    stable = exact and publications == [(p.name, p.stat().st_ino, True) for p in final]
    record = dict(
        page=page,
        writes=streams,
        opens=len(handles),
        renames=len(publications),
        files=len(added),
        partial=sum(p.name.endswith(".part") for p in added),
        preserved=all(p.is_file() and p.read_bytes() == data for p, data in original.items()),
        exact=exact and set(final) == added,
        sameFile=stable,
        heldSha256=sha256(final[1].read_bytes()).hexdigest() if exact else None,
        operations=db_snapshot(db)["operations"] - count,
        start=len(host.calls("turn/start")),
        steer=len(host.calls("turn/steer")),
        versionStable=(await view.select()) == version,
    )
    print("OBS", json.dumps(record, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    assert __debug__ and sys.argv[1:] == ["B", "transport", "desktop"]
    assert Path.cwd() == Path("/lab") and Path.home() == Path("/r/home") and Path("/rc/B").is_file()
    assert {name for _, name in socket.if_nameindex()} == {"lo"}
    os.umask(0o077)
    rotate = project.rotate
    profile = adapter.profile
    edge = project.free_port()

    def local_profile(root, name, port):
        assert edge > 1024 and edge not in (6202, 7002, 8001, port)
        config = profile(root, name, port)
        with config.open("a") as stream:
            origins = [f"https://127.0.0.1:{p}" for p in (port, edge)]
            print("origins = " + json.dumps(origins), file=stream)
        return config

    async def rotated(actor, previous, secret):
        result = await rotate(actor, previous, secret)
        PASSWORD.append(secret)
        return result

    with (
        TemporaryDirectory(dir="/r") as tmp,
        private_environment(Path(tmp)),
        patch.object(adapter, "profile", local_profile),
        patch.object(project, "rotate", rotated),
        patch.object(project, "CAP", 131072),
        patch.object(project, "exercise", exercise),
        patch.object(project, "start_python", packaged),
    ):
        asyncio.run(project.run(Path(tmp), None, None))
    finish()
