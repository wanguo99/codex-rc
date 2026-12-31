"""INT-086 client, run only by decision_086 in a private HTTPS and SFTP namespace."""

import asyncio
from hashlib import sha256
import json
from pathlib import Path
import ssl
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import asyncssh
from decision_086_adapter import packaged, project
from rust_contract import finish
from rust_diff import check, db_snapshot, private_environment
from rust_fixture import ENROLL, success

PAYLOAD = b"B" * 131072


def request_key(req):
    # Compare the full in-memory request without emitting private headers.
    return req.method, req.url, req.headers.raw, req.content


async def lost_reply(req, cert, disconnect):
    url = req.url
    check(url.scheme == "https" and url.host == "127.0.0.1" and url.port > 1024, "private HTTPS")
    check(req.method == "POST" and req.url.path.endswith("/project-files"), "H101")
    tls = ssl.create_default_context(cafile=str(cert))
    reader, writer = await asyncio.open_connection(url.host, url.port, ssl=tls)
    try:
        disconnect.append(writer)
        # The synthetic SFTP host drops this client's TLS stream just after
        # publication, before it acknowledges rename to the program.
        writer.write(b"POST " + url.raw_path + b" HTTP/1.1\r\n")
        for key, value in req.headers.raw:
            writer.write(key + b": " + value + b"\r\n")
        writer.write(b"\r\n" + req.content)
        await writer.drain()
        body = await asyncio.wait_for(reader.read(1), 10)
        check(not body and reader.at_eof() and not disconnect, "reply arrived before drop")
    finally:
        writer.close()
        await writer.wait_closed()


async def trial(kind, name, project_view, host, db):
    folder = host.file_root / "workspace"
    path = folder / name
    version = await project_view.select()
    actor = project_view.client
    first, again = [project_view.request(PAYLOAD, version, name=name) for _ in range(2)]
    check(request_key(first) == request_key(again), "different retry")
    check(first.headers["Content-Length"] == str(len(PAYLOAD)), "wrong upload size")
    check(not path.exists(), "occupied file")
    baseline = set(host.file_root.rglob("*"))
    baseline_files = {p: p.read_bytes() for p in baseline if p.is_file()}
    count = db_snapshot(db)["operations"]
    reached, release = asyncio.Event(), asyncio.Event()
    disconnect = []
    opens, writes, renames = [], [], []
    real = asyncssh.SFTPServer
    original_open, original_write, original_rename = real.open, real.write, real.rename

    def opened(server, remote, flags, attrs):
        check(remote.startswith(b"/workspace/.codex-rc-upload-") and remote.endswith(b".part"), "staging")
        check(flags & asyncssh.FXF_EXCL and flags & asyncssh.FXF_CREAT, "exclusive")
        opens.append(remote)
        return original_open(server, remote, flags, attrs)

    async def written(server, file, offset, data):
        result = original_write(server, file, offset, data)
        writes.append([offset, len(data), result])
        if kind == "overlap" and not reached.is_set():
            reached.set()
            await asyncio.wait_for(release.wait(), 10)
        return result

    def published(server, old, new):
        check(old in opens and new == b"/workspace/" + name.encode(), "publication path")
        result = original_rename(server, old, new)
        renames.append(path.stat().st_ino)
        if kind == "lost" and disconnect:
            check(path.read_bytes() == PAYLOAD, "incomplete publication before lost receipt")
            disconnect.pop().transport.abort()
        return result

    def sample():
        added = set(host.file_root.rglob("*")) - baseline
        files = [p for p in added if p.is_file()]
        private = [p for p in files if p.name.endswith(".part")]
        return [len(opens), len(writes), len(renames), len(added), len(private), int(path.is_file())]

    async def second():
        check(request_key(first) == request_key(again), "mutated request")
        reply = await actor.send(again)
        check(request_key(first) == request_key(again), "mutated resend")
        return reply

    with (
        patch.object(real, "open", opened),
        patch.object(real, "write", written),
        patch.object(real, "rename", published),
    ):
        if kind == "overlap":
            task = asyncio.create_task(actor.send(first))
            try:
                await asyncio.wait_for(reached.wait(), 10)
                before = sample()
                retry = await second()
                after = sample()
                check(not task.done(), "lost overlap")
            finally:
                release.set()
                initial = await task
        else:
            if kind == "lost":
                initial = None
                await lost_reply(first, db.parent / "tls.crt", disconnect)
            else:
                initial = await actor.send(first)
            before = sample()
            retry = await second()
            after = sample()
        final = sample()
    if initial is not None and initial.status_code == 201:
        project.published(initial, name, PAYLOAD, version)
    same_file = path.is_file() and not path.is_symlink() and renames == [path.stat().st_ino]
    content = path.read_bytes() if same_file else b""
    original_files = set(host.file_root.rglob("*")) == baseline | {path} and all(
        p.read_bytes() == data for p, data in baseline_files.items()
    )
    marker = dict(
        kind=kind,
        sameRequest=True,
        first=initial.status_code if initial is not None else 0,
        dropAfterRename=initial is None,
        retry=retry.status_code,
        code=retry.json().get("code"),
        before=before,
        after=after,
        final=final,
        writes=writes,
        originalFiles=original_files,
        sameFile=same_file,
        size=len(content),
        contentSha256=sha256(content).hexdigest(),
        operations=db_snapshot(db)["operations"] - count,
        start=len(host.calls("turn/start")),
        steer=len(host.calls("turn/steer")),
    )
    check(marker["code"] in (None, "HTTP_409", "HTTP_429", "HTTP_503"), "unreviewed status")
    print("INT086", json.dumps(marker, separators=(",", ":")), flush=True)


async def exercise(actor, host, db, rust, peer, second):
    check(rust == (sys.argv[1] == "C"), "backend mismatch")
    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
    view = project.Project(actor, link["targetId"], link["connectionEpoch"])
    request = dict(connectionEpoch=view.epoch, operationId=str(uuid4()))
    check(success(await actor.post(view.base + "/resume", json=request))["state"] == "confirmed", "resume")
    for kind, name in (("sequence", "first.bin"), ("overlap", "overlap.bin"), ("lost", "held.bin")):
        await trial(kind, name, view, host, db)


if __name__ == "__main__":
    assert __debug__ and sys.argv[1:] in (["A"], ["C"]) and Path.cwd() == Path("/lab")
    binary = Path("/rc") / sys.argv[1]
    assert binary.is_file()
    with (
        TemporaryDirectory() as name,
        private_environment(Path(name)),
        patch.object(project, "CAP", len(PAYLOAD)),
        patch.object(project, "exercise", exercise),
        patch.object(project, "start_python", packaged),
    ):
        asyncio.run(project.run(Path(name), binary if sys.argv[1] == "C" else None, None))
    if sys.argv[1] == "C":
        print("INT rust", flush=True)
    finish()
