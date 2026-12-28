"""P2-01. Exercise device-bound workbench limits, frame validation and dynamic authorization."""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile

from websockets.exceptions import ConnectionClosed, InvalidStatus

from codex_rc.events import WorkbenchPong, client_message
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import eventually, login, success, workbench
from test_rust_accounts import USERS, rotate
from test_rust_device_switch import device, expire
from test_rust_recovery_start import restart


MAX_SEQUENCE = 2**53 - 1


def main(description, cases):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--candidate-only", action="store_true")
    group.add_argument("--python-only", action="store_true")
    parser.add_argument("--case", choices=list(cases), action="append")
    args = parser.parse_args()
    if args.candidate_only and not args.binary:
        parser.error("--candidate-only requires the candidate executable")
    binaries = [] if args.candidate_only else [None]
    if args.binary and not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    dist = args.dist.resolve(strict=True)
    for name in args.case or cases:
        for binary in binaries:
            label = "Rust" if binary else "Python"
            print(label, name, flush=True)
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                root = Path(tmp)
                (root / "known_hosts").touch(mode=0o600)
                port = free_port()
                asyncio.run(cases[name](root, binary, dist, port))
            print("PASS", label, name, flush=True)
    finish()


@asynccontextmanager
async def profile(root, binary, dist, port):
    service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
    url = f"https://127.0.0.1:{port}"
    with service as (initial, cert, path):
        async with login(url, cert.parent, initial) as owner:
            password = secrets.token_urlsafe(24)
            await rotate(owner, initial, password)
            yield owner, password, url, cert.parent, path


def stream(client, state):
    return workbench(client, client.headers["Origin"], state, device(client))


async def first(ws):
    check(ws.subprotocol == "codex-rc-v2", "negotiated v2")
    frame = json.loads(await asyncio.wait_for(ws.recv(), 5))
    check(frame["type"] == "targets.changed" and frame["schemaVersion"] == 2, "initial map")
    check(set(frame) <= {"type", "schemaVersion", "targets", "transcriptRecoveryV1"}, "metadata only")
    return frame["targets"]


async def count(client, expected):
    async def reached():
        return success(await client.get("diagnostics"))["eventStreams"] == expected

    await eventually(reached)


async def capacity(root, binary, dist, port):
    # Provisioning includes six forced password changes. Keep those in a
    # separate service lifetime from measuring simultaneous WSS registrations.
    async with profile(root, binary, dist, port) as (admin, password, url, state, _):
        users = {"admin": password}
        for n in range(1, 6):
            username = f"reader{n}"
            temporary, users[username] = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
            success(await admin.post(USERS, json=dict(username=username, password=temporary)))
            async with login(url, state, temporary, username) as reader:
                await rotate(reader, temporary, users[username])
    async with AsyncExitStack() as clients:
        clients.enter_context(start_rust(root, port, binary) if binary else start_python(root, port, dist))
        owners = []
        for n, (username, secret) in enumerate(users.items()):
            group = []
            for _ in range(4 if n == 0 else 2 if n == 5 else 3):
                group.append(await clients.enter_async_context(login(url, state, secret, username)))
            owners.append(group)
        admin = owners[0][0]
        async with AsyncExitStack() as sockets:

            async def open_slot(actor):
                try:
                    ws = await sockets.enter_async_context(stream(actor, state))
                except InvalidStatus as exc:
                    # Closing with 1013 before accept is an HTTP 403 on the wire.
                    check(exc.response.status_code == 403, "pre-upgrade capacity refusal")
                    return None
                check(await first(ws) == {}, "empty owner map")
                return ws

            async def fill(actor, total):
                result = await asyncio.gather(*(open_slot(actor) for _ in range(total)))
                check(all(result), "free slots accepted")
                return result

            first_group = owners[0]
            device_slots = await fill(first_group[0], 4)
            check(not await open_slot(first_group[0]), "fifth device socket refused")
            await device_slots[0].close()
            await count(admin, 3)
            await fill(first_group[0], 1)
            await fill(first_group[1], 4)
            await fill(first_group[2], 4)
            check(not await open_slot(first_group[3]), "thirteenth owner socket refused")
            await device_slots[1].close()
            await count(admin, 11)
            await fill(first_group[3], 1)
            await count(admin, 12)
            for group in owners[1:5]:
                for actor in group:
                    await fill(actor, 4)
                await count(group[0], 12)
            # At 63, two free devices race for the last global slot.
            left, right = owners[-1]
            await fill(left, 3)
            pair = await asyncio.gather(open_slot(left), open_slot(right))
            check(sum(bool(ws) for ws in pair) == 1, "global capacity is exactly 64")
            await count(left, 4)
            check(not await open_slot(right), "global limit applies independently of user and device")
            winner = next(ws for ws in pair if ws)
            await winner.close()
            await count(left, 3)
            await fill(right, 1)
            check(not await open_slot(right), "release returned only one slot")
        await asyncio.gather(*(count(group[0], 0) for group in owners))


async def expect_close(ws, code, label, seconds=3.5):
    try:
        async with asyncio.timeout(seconds):
            await ws.recv()
    except ConnectionClosed as exc:
        check(exc.rcvd and exc.rcvd.code == code and not exc.rcvd.reason, (label, "close", ws.close_code))
    else:
        raise AssertionError((label, "unexpected delivery"))


def message(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def ping(number):
    return message(dict(type="workbench.ping", sequence=number))


async def pong(ws, sequence):
    result = json.loads(await asyncio.wait_for(ws.recv(), 3))
    expected = WorkbenchPong(type="workbench.pong", schemaVersion=2, sequence=sequence).model_dump()
    check(result == expected, "exact pong")


async def churn(root, binary, dist, port):
    async with profile(root, binary, dist, port) as (owner, _, _, state, _):
        for _ in range(31):
            async with stream(owner, state) as ws:
                check(await first(ws) == {}, "new registration after normal close")
        await count(owner, 0)


async def valid(root, binary, dist, port):
    async with profile(root, binary, dist, port) as (owner, _, _, state, _), stream(owner, state) as ws:
        check(not await first(ws), "initial registration")
        for frame in (
            dict(type="workbench.visibility", visible=True),
            dict(type="workbench.visibility", visible=False),
            dict(type="transcript.subscribe", scope=None, subscription=4, transcriptRecoveryV1=True),
            dict(type="transcript.subscribe", scope=None, subscription=4),
            dict(type="transcript.subscribe", scope=None, subscription=1),
        ):
            await ws.send(message(frame))
        await ws.send(ping(MAX_SEQUENCE).ljust(2048))
        await pong(ws, MAX_SEQUENCE)
        scope = dict(target="甲" * 512, epoch="乙" * 512, threadId="丙" * 512)
        bounded = message(
            dict(type="transcript.subscribe", scope=scope, subscription=MAX_SEQUENCE, activity=True)
        ).ljust(2048)
        client_message(bounded)
        await ws.send(bounded)
        frame = json.loads(await asyncio.wait_for(ws.recv(), 3))
        check(
            frame
            == dict(
                type="transcript.live",
                schemaVersion=2,
                subscription=MAX_SEQUENCE,
                targetId=scope["target"],
                epoch=scope["epoch"],
                threadId=scope["threadId"],
                reset=True,
                turns=[],
                activity=None,
            ),
            "nonexistent bounded selection is empty",
        )
        await ws.send(ping(1))
        await pong(ws, 1)


def rejected():
    scope = dict(target="a", epoch="b", threadId="c")
    subscription = dict(type="transcript.subscribe", subscription=1, scope=None)
    for label, raw in (
        ("broken JSON", "{"),
        ("array", "[]"),
        ("oversize", ping(1).ljust(2049)),
        ("unsupported", message({"type": "turn/start"})),
        ("inbound pong", message({"type": "workbench.pong", "sequence": 1})),
        ("extra ping field", message(dict(type="workbench.ping", sequence=1, scope=None))),
        ("extra visibility field", message(dict(type="workbench.visibility", visible=True, ignored=1))),
        ("nonboolean visibility", message(dict(type="workbench.visibility", visible=1))),
        ("missing scope", message(dict(type="transcript.subscribe", subscription=1))),
        ("activity", message(subscription | {"activity": 1})),
        ("recovery", message(subscription | {"transcriptRecoveryV1": "true"})),
        ("extra subscribe field", message(subscription | {"ignored": False})),
        ("extra scope field", message(subscription | {"scope": scope | {"ignored": False}})),
    ):
        yield label, raw
    for n in [0, -1, 2**53, 1.0, True, "1"]:
        yield "ping sequence " + repr(n), ping(n)
        yield "selection sequence " + repr(n), message(subscription | {"subscription": n})
    for key in scope:
        for value in ["", "界" * 513]:
            yield key + " length " + str(len(value)), message(subscription | {"scope": scope | {key: value}})


async def invalid(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (owner, password, url, state, _),
        login(url, state, password) as other,
    ):
        for i, (label, raw) in enumerate(rejected()):
            try:
                client_message(raw)
            except ValueError:
                pass
            else:
                raise AssertionError(("reference accepts", label))
            async with stream(owner if i % 2 else other, state) as ws:
                await first(ws)
                await ws.send(raw)
                await expect_close(ws, 1008, label)
        async with stream(owner, state) as ws:
            await first(ws)
            await ws.send(ping(1).encode())
            await expect_close(ws, 1008, "binary")


async def limits(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (admin, password, url, state, _),
        login(url, state, password) as client,
    ):
        async with stream(client, state) as ws:
            await first(ws)
            await ws.send("{")
            await expect_close(ws, 1008, "invalid input does not debit device budget")
        async with stream(client, state) as ws:
            await first(ws)
            for _ in range(599):
                await ws.send(message(dict(type="workbench.visibility", visible=False)))
            await ws.send(ping(600))
            await pong(ws, 600)
            # The model is validated before charging an accepted frame.
            await ws.send("{")
            await expect_close(ws, 1008, "malformed input at budget limit")
        async with stream(client, state) as ws:
            await first(ws)
            await ws.send(ping(601))
            await expect_close(ws, 1013, "device frame limit")
        async with stream(admin, state) as ws:
            await first(ws)
            await ws.send(ping(1))
            await pong(ws, 1)


async def lifetime(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (owner, password, url, state, database),
        login(url, state, password) as peer,
    ):
        with closing(sqlite3.connect(database, isolation_level=None)) as db:
            async with stream(owner, state) as ws, stream(peer, state) as observer:
                await first(ws)
                await first(observer)
                await count(owner, 2)
                # A voluntary confirmation updates issued_at for this login
                # without replacing the Web identity bound to its open stream.
                success(await owner.post("auth/confirm", json=dict(password=password)))
                await ws.send(ping(3))
                await pong(ws, 3)
                expire(db, peer)
                await expect_close(observer, 1008, "idle expiry")
                await count(owner, 1)
                await ws.send(ping(1))
                await pong(ws, 1)
            initial = secrets.token_urlsafe(24)
            success(await owner.post(USERS, json=dict(username="reader", password=initial)))
            async with login(url, state, initial, "reader") as worker:
                try:
                    async with stream(worker, state):
                        raise AssertionError("password rotation required before registration")
                except InvalidStatus as exc:
                    check(exc.response.status_code == 403, "temporary password denied before upgrade")
                await rotate(worker, initial, secrets.token_urlsafe(24))
                for change in ("role", "password"):
                    async with stream(worker, state) as ws:
                        await first(ws)
                        if change == "role":
                            db.execute("UPDATE users SET platform_role='admin' WHERE username='reader'")
                        else:
                            db.execute("UPDATE users SET must_change_password=1 WHERE username='reader'")
                        await ws.send(ping(2))
                        await expect_close(ws, 1008, change)
            await count(owner, 0)


async def restore(root, binary, dist, port):
    url = f"https://127.0.0.1:{port}"

    def server():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with restart(root, server, url, 1) as (hosts, _, cert, _):
        host = hosts[0]
        async with stream(host.owner, cert.parent) as ws:
            initial = await first(ws)
            # No visibility, ping or transcript frame is sent by the browser.
            await host.auth.next()
            current = await host.online(host.owner)
            async with asyncio.timeout(6):
                while current["targetId"] not in initial:
                    frame = json.loads(await ws.recv())
                    if frame["type"] == "targets.changed":
                        initial = frame["targets"]
            check(initial[current["targetId"]]["epoch"] == current["connectionEpoch"], "restored epoch")
            check(len(host.auth) == 2, "one scheduled restoration")


if __name__ == "__main__":
    main(
        __doc__,
        dict(
            capacity=capacity,
            churn=churn,
            valid=valid,
            invalid=invalid,
            limits=limits,
            lifetime=lifetime,
            restore=restore,
        ),
    )
