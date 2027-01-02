"""P2-10 F07-043. Drain two live devices and one shared H108 read on ordinary RC exit."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from hashlib import blake2s
from pathlib import Path
import secrets
import signal
import tempfile
from types import SimpleNamespace

from websockets.exceptions import ConnectionClosed

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, login, success, workbench
from test_rust_accounts import rotate
from test_rust_crash import own_child, snapshot
from test_rust_history_merge import LiveHistory
from test_rust_history_pages import ITEMS, TURNS
from test_rust_live_negotiation import initial
from test_rust_live_scope import Stream, latest


async def connect(stack, client, url, tls, scope):
    socket = await stack.enter_async_context(workbench(client, url, tls, client.headers["X-RC-Device"]))
    stream = Stream(socket, scope)
    hello = await stream.read()
    check(
        hello["type"] == "targets.changed" and hello["targets"][stream.target]["epoch"] == scope.epoch,
        "wrong connection epoch",
    )
    stream.recovery = hello.get("transcriptRecoveryV1") is True
    return stream


async def subscribe(stream):
    view = await initial(stream)
    check(latest(view)["text"] == "live", "missing running turn")
    return stream, view["streamId"]


async def changed(stream, identity, suffix):
    frame = await stream.live()
    check(
        frame["streamId"] == identity
        and frame["baseSeq"] == 1
        and frame["seq"] == 2
        and latest(frame).get("delta") == suffix
        and "text" not in latest(frame),
        "device lost its live suffix while waiting on storage",
    )


async def closed(stream):
    try:
        while True:
            check((await stream.read())["type"] == "targets.changed", "unexpected update or replay on exit")
    except ConnectionClosed as exc:
        check(
            exc.rcvd is not None and exc.rcvd.code == 1012 and not exc.rcvd.reason, "unclean workbench close"
        )


def version(previous, text):
    return blake2s((previous + "\0" + text).encode(), digest_size=12).hexdigest()


async def drain(host, child, binary, clients, streams, path):
    suffix = "-更新🙂"
    async with asyncio.TaskGroup() as group:
        reads = [group.create_task(c.get(path + "/transcript", timeout=10)) for c in clients]
        try:
            await asyncio.wait_for(host.waiting.wait(), 5)
            await host.notify("item/agentMessage/delta", turnId="current", itemId="answer", delta=suffix)
            await asyncio.gather(*(changed(stream, key, suffix) for stream, key in streams))
            check(not any(job.done() for job in reads), "both history requests must be in flight")
            commands = host.commands.copy()
            if binary:
                child.send_signal(signal.SIGTERM)
            else:
                child.stdin.close()
            # Observe shutdown through both sockets before releasing the stale disk page.
            async with asyncio.timeout(3):
                await asyncio.gather(*(closed(stream) for stream, _ in streams))
            check(child.poll() is None and not any(job.done() for job in reads), "abandoned HTTP readers")
        finally:
            host.release_items.set()
    for job in reads:
        response = job.result()
        check(response.status_code == 200, ("in-flight transcript", response.status_code))
        (row,) = success(response)["turns"]
        (answer,) = row["items"]
        check(
            row["id"] == "current"
            and row["status"] == "inProgress"
            and answer["id"] == "answer"
            and answer["text"] == "live" + suffix
            and answer["contentVersion"] == version(version("answer", "live"), suffix),
            "drained read lost the verified live turn",
        )
    check(await asyncio.to_thread(child.wait, timeout=8) == 0, "service failed to drain")
    async with asyncio.timeout(3):
        while host.channels or host.clients:
            await asyncio.sleep(0.025)
    check(host.commands == commands, "SSH command during shutdown")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        host = await stack.enter_async_context(LiveHistory(root, "interleaved").listen())
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        child, first, cert, database = stack.enter_context(own_child(service, root, binary))
        owner = await stack.enter_async_context(login(url, cert.parent, first))
        password = secrets.token_urlsafe(24)
        await rotate(owner, first, password)
        peer = await stack.enter_async_context(login(url, cert.parent, password))
        clients = (owner, peer)
        check(owner.headers["X-RC-Device"] != peer.headers["X-RC-Device"], "duplicate device")
        base = "targets/" + success(await owner.post(ENROLL, json=host.enrollment(False)))["targetId"]
        prefs = success(await owner.get(base + "/preferences"))
        scope = SimpleNamespace(base=base, epoch=prefs["epoch"])
        path = base + "/threads/" + ACTIVE
        devices = [await connect(stack, client, url, cert.parent, scope) for client in clients]
        async with asyncio.timeout(10):
            while (
                not host.calls("thread/resume")
                or not success(await peer.get(path + "/control"))["thread"]["attached"]
            ):
                await asyncio.sleep(0.04)
        streams = [await subscribe(device) for device in devices]
        check(streams[0][1] != streams[1][1], "shared stream identity")
        await drain(host, child, binary, clients, streams, path)
        check(
            len(host.auth) == 1 and len(host.readers) == 1 and host.paths == [host.expected_path] * 2,
            "reconnected or wrong path",
        )
        check(len(host.calls("thread/resume")) == 1, "duplicate attachment")
        check(len(host.calls(TURNS)) == len(host.calls(ITEMS)) == 1, "duplicate history read")
        # Include notifications, which have no id and bypass the fixture RPC dispatcher.
        expected = {
            "initialize",
            "initialized",
            "account/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            TURNS,
            ITEMS,
        }
        extra = {frame.get("method") for frame in host.frames} - expected
        check(not host.responses and not host.unexpected and not extra, ("unexpected native action", extra))
        check(not snapshot(database)["central_operations"], "unexpected journal write")
    print("PASS", "Rust" if binary else "Python", "two live devices, shared history, clean exit", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
