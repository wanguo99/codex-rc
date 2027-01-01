"""P0-05A. Check staged shutdown notices using disposable local HTTPS/WSS processes only."""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, closing
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
import tempfile

from websockets.exceptions import ConnectionClosed, InvalidStatus

from codex_rc.__main__ import _staged_update
from codex_rc.events import ServiceUpdating
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login, success, workbench
from test_rust_accounts import USERS, rotate

ROOT = Path(__file__).resolve().parents[1]
# Keep the reference server, event handlers and shutdown path intact. Only
# emulate the packaging attributes of this private child, as in test_service_notice.
REFERENCE = """
import sys
from rust_diff_python import _serve
sys.frozen = True
sys.executable = sys.argv[1]
_serve()
"""


def stage(program, case, marker):
    old = program.with_name(program.name + ".old")
    journal = program.with_name("publish-transaction.json")
    for path in (old, journal):
        path.unlink(missing_ok=True)
    if case == "ordinary":
        return
    if case == "different":
        old.touch()
    elif case == "old symlink":
        old.symlink_to(program)
    elif case != "missing old":
        old.hardlink_to(program)
    if case == "missing journal":
        return
    prepared = json.dumps(
        {"phase": "prepared", "private": marker, "label": "合成"}, ensure_ascii=False
    ).encode()
    if case == "journal symlink":
        source = program.with_name("staged.json")
        source.write_bytes(prepared)
        journal.symlink_to(source)
    elif case == "pipe":
        os.mkfifo(journal, 0o600)
    else:
        journal.write_bytes(
            {
                "wrong phase": prepared.replace(b"prepared", b"switching"),
                "bad JSON": b"{",
                "bad UTF-8": b"\xff",
                "array": b"[]",
                "missing phase": b"{}",
                "over limit": prepared.rjust(4097),
                "exact limit": prepared.rjust(4096),
            }.get(case, prepared)
        )


@asynccontextmanager
async def restarted(root, program, state, port, dist, rust):
    if rust:
        cmd = [str(program), "-c", str(root / "test.toml")]
    else:
        cmd = [sys.executable, "-B", "-s", "-P", "-c", REFERENCE, str(program)]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=state,
        env=dict(os.environ, PYTHONPATH=os.pathsep.join(str(ROOT / p) for p in ("backend", "scripts"))),
        umask=0o077,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        if not rust:
            # Use the already bootstrapped state. No credentials in arguments.
            policy = dict(remember_days=30, external_origin=False, public_registration=False)
            proc.stdin.write(
                json.dumps([port, "", str(dist.resolve()), "manual", {}, policy]).encode() + b"\n"
            )
            await proc.stdin.drain()
        async with asyncio.timeout(20):
            while line := await proc.stdout.readline():
                if (rust and b"is available" in line) or (not rust and line == b"ready\n"):
                    break
            else:
                raise AssertionError("isolated notice service failed to restart")
        yield proc
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        proc.stdin.close()


async def observe(ws, expected, case):
    notice = False
    try:
        while True:
            raw = await ws.recv()
            check(expected and not notice and isinstance(raw, str), (case, "unexpected frame"))
            data = json.loads(raw)
            check(data == {"type": "service.updating", "schemaVersion": 2}, (case, "private update payload"))
            ServiceUpdating.model_validate(data, strict=True)
            notice = True
    except ConnectionClosed as exc:
        close = exc.rcvd
    check(notice == expected, (case, "notice", notice))
    # A close code by itself never signals a staged update. Uvicorn can
    # also use 1012 during ordinary shutdown.
    if expected:
        check(close is not None and close.code == 1012 and not close.reason, (case, "update close"))


async def shutdown(proc, rust, streams, expected, case, private):
    if rust:
        proc.terminate()
    else:
        proc.stdin.close()
    async with asyncio.timeout(2):
        await asyncio.gather(
            *(observe(ws, active, case) for ws, active in zip(streams, expected, strict=True))
        )
        output, error = await proc.communicate()
    check(proc.returncode == 0, (case, "graceful shutdown"))
    check(not any(value.encode() in output + error for value in private), (case, "private service log"))


async def run(root, binary, dist):
    rust = binary is not None
    program = root / "codex-rc"
    if rust:
        shutil.copyfile(binary, program)
        program.chmod(0o700)
    else:
        program.touch(mode=0o600)
    (root / "known_hosts").touch(mode=0o600)
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    temporary = secrets.token_urlsafe(24)
    rotated = secrets.token_urlsafe(24)
    marker = secrets.token_hex(16)
    async with AsyncExitStack() as sessions:
        service = start_rust(root, port, program) if rust else start_python(root, port, dist)
        with service as (initial, cert, database):
            state = cert.parent
            admin = await sessions.enter_async_context(login(url, state, initial))
            await rotate(admin, initial, password)
            success(await admin.post(USERS, json={"username": "worker", "password": temporary}))
            worker = await sessions.enter_async_context(login(url, state, temporary, "worker"))
            await rotate(worker, temporary, rotated)
            last = await sessions.enter_async_context(login(url, state, password))
            private = [initial, password, temporary, rotated, marker]
            for client in (admin, worker, last):
                private.append(client.headers["X-RC-Device"])
                private.extend(client.cookies.values())

        cases = (
            "ordinary",
            "prepared",
            "different",
            "old symlink",
            "missing old",
            "missing journal",
            "journal symlink",
            "pipe",
            "wrong phase",
            "array",
            "missing phase",
            "bad JSON",
            "bad UTF-8",
            "over limit",
            "exact limit",
        )
        for case in cases:
            valid = case in ("prepared", "exact limit")
            async with AsyncExitStack() as sockets, restarted(root, program, state, port, dist, rust) as proc:
                streams = []
                expected = []
                clients = (admin, worker, last) if valid else (admin,)
                for client in clients:
                    device = client.headers["X-RC-Device"]
                    ws = await sockets.enter_async_context(workbench(client, url, state, device))
                    check(ws.subprotocol == "codex-rc-v2", "workbench negotiated")
                    frame = json.loads(await asyncio.wait_for(ws.recv(), 3))
                    check(
                        frame["type"] == "targets.changed"
                        and frame["schemaVersion"] == 2
                        and not frame["targets"],
                        "initial snapshot",
                    )
                    streams.append(ws)
                    expected.append(valid)
                stage(program, case, marker)
                check(_staged_update(program) == valid, (case, "reference predicate"))
                if case == "exact limit":
                    with closing(sqlite3.connect(database, isolation_level=None)) as db:
                        db.execute(
                            "UPDATE devices SET revoked_at=unixepoch() WHERE id=?",
                            (last.headers["X-RC-Device"],),
                        )
                    expected[-1] = False
                if case == "prepared":
                    # A cookie alone cannot subscribe with another device's protocol.
                    try:
                        async with workbench(admin, url, state, worker.headers["X-RC-Device"]):
                            raise AssertionError("unbound workbench")
                    except InvalidStatus as denied:
                        check(denied.response.status_code == 403, "device binding")
                    # One device cannot acknowledge the close right away.
                    slow = streams[-1].transport
                    slow.pause_reading()
                    asyncio.get_running_loop().call_later(0.6, slow.resume_reading)
                await shutdown(proc, rust, streams, expected, case, private)
                print("PASS", "Rust" if rust else "Python", case, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
