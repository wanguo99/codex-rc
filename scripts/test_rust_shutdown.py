"""P0-05A. Exercise TLS drain of disposable loopback Python and Rust services."""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from http.client import HTTPResponse
import json
from pathlib import Path
import secrets
import signal
import socket
import sqlite3
import ssl
import tempfile
import time

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Host, Target
from test_rust_crash import no_replay, own_child, snapshot
from test_rust_roles import online
from test_rust_scopes import appearance


def connect(stack, port, tls=None):
    peer = stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout=8))
    if tls:
        peer = stack.enter_context(tls.wrap_socket(peer, server_hostname="127.0.0.1"))
    return peer


def idle(stack, port, tls):
    incomplete = connect(stack, port)
    incomplete.sendall(b"\x16\x03")
    peer = connect(stack, port, tls)
    peer.sendall(f"GET /api/v2/health/live HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
    with HTTPResponse(peer) as response:
        response.begin()
        check(response.status == 200 and json.load(response) == {"status": "ok"}, "live probe")
        check(not response.will_close, "missing HTTP keepalive")
    # Stop with both sockets open. The idle TLS peer neither reads nor
    # acknowledges close_notify until the child process has actually exited.
    return incomplete, peer


async def upload(port, cert, initial):
    async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as actor:
        await rotate(actor, initial, secrets.token_urlsafe(24))
        revision = success(await actor.get("appearance"))["revision"]
        # Only the common settings subset is used as an ordinary in-flight write.
        return actor.build_request(
            "PUT", "appearance", json=appearance(revision, "dark"), headers={"Expect": "100-continue"}
        ), revision


def begin(peer, request):
    headers = b"".join(name + b": " + value + b"\r\n" for name, value in request.headers.raw)
    peer.sendall(b"PUT /api/v2/appearance HTTP/1.1\r\n" + headers + b"\r\n")
    interim = b""
    while b"\r\n\r\n" not in interim:
        chunk = peer.recv(1024)
        check(chunk and len(interim) < 4096, "missing 100 Continue")
        interim += chunk
    check(interim.startswith(b"HTTP/1.1 100 "), "request never reached the body reader")
    peer.sendall(request.content[:-1])


def complete(peer, last_byte, revision):
    time.sleep(4.25)
    peer.sendall(last_byte)
    with HTTPResponse(peer) as response:
        response.begin()
        check(response.status == 200, "active request rejected")
        value = json.load(response)
        check(value["revision"] == revision + 1 and value["settings"]["theme"] == "dark", "lost write")
    peer.close()
    return time.monotonic()


def run(binary, dist, active):
    port = free_port()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)), ExitStack() as stack:
        root = Path(tmp)
        if binary:
            profile = root / "test.toml"
            profile.write_text(f"port={port}\nconfig_dir='state'\n")
            profile.chmod(0o600)
            server = start_rust(root, port, binary)
        else:
            server = start_python(root, port, dist)
        with server as (initial, cert, _):
            tls = ssl.create_default_context(cafile=str(cert))
            if active:
                request, revision = asyncio.run(upload(port, cert, initial))
                peer = connect(stack, port, tls)
                begin(peer, request)
                pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
                result = pool.submit(complete, peer, request.content[-1:], revision)
            else:
                incomplete, peer = idle(stack, port, tls)
            # The fixture context sends SIGINT to the Rust process or asks
            # the reference ServiceServer to shut down via its private pipe.
            before = time.monotonic()
        elapsed = time.monotonic() - before
        if active:
            received = result.result(timeout=6) - before
            check(4 < received < 5, "active response missed the graceful window")
            check(4 < elapsed < 6.5, "shutdown did not drain the active request")
        else:
            check(elapsed < (2 if binary else 5), "idle TLS consumed shutdown deadline")
            check(incomplete.recv(1) == b"" and peer.recv(1) == b"", "idle peer still open")
    case = "in-flight PUT after 4.25 s" if active else "incomplete handshake and idle keepalive"
    print(f"PASS {'Rust' if binary else 'Python'} {case}, exit in {elapsed:.2f} s", flush=True)


async def in_flight(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with Host(root).listen() as host:
        with (
            own_child(service(), root, binary) as (child, initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db,
        ):
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as client:
                await rotate(client, initial, password)
                link = success(await client.post(ENROLL, json=host.enrollment(remember=False)))
                target = Target(client, host, db, link)
                check(success(await target.resume(0, target.body()))["state"] == "confirmed", "resume")
                body = target.body(text="fixture", expectedTurnId=None)
                async with host.hold("turn/start", [target.message(0, body)]) as tasks:
                    check(target.row(body)["state"] == "submitting", "live receipt")
                    if binary:
                        child.send_signal(signal.SIGTERM)
                    else:
                        child.stdin.close()
                    # A closed listener proves shutdown has started before
                    # the synthetic native peer returns its genuine result.
                    async with asyncio.timeout(2):
                        while True:
                            try:
                                _, probe = await asyncio.open_connection("127.0.0.1", port)
                            except ConnectionRefusedError:
                                break
                            probe.close()
                            await probe.wait_closed()
                            await asyncio.sleep(0.025)
                    check(not tasks[0].done() and child.poll() is None, "abandoned response")
                receipt = success(tasks[0].result())
                check(receipt["state"] == "confirmed" and target.row(body)["state"] == "confirmed", "drained")
            check(await asyncio.to_thread(child.wait, timeout=6) == 0, "service exit")
        before = snapshot(path)
        with service() as (initial, cert, path):
            check(not initial and before == snapshot(path), "restart changed receipt")
            async with login(url, cert.parent, password) as client:
                await online(client, host, target.id)
                check(success(await client.get(target.record(body))) == receipt, "lost receipt")
                retry = await client.post(target.thread(0) + "/messages", json=body)
                check(success(retry) == receipt, "duplicate receipt")
        no_replay(host)
    print("PASS", "Rust" if binary else "Python", "in-flight native write confirmed once across shutdown")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        for active in (False, True):
            run(binary, args.dist.resolve(strict=True), active)
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(in_flight(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
