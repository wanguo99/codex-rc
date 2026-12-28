"""F07-039/040. Check durable startup claims against synthetic Linux endpoints only."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from pathlib import Path
import secrets
import shlex
import sqlite3
import tempfile
from uuid import uuid4

from codex_rc.server.ssh_connector import LINUX_DAEMON_START_COMMAND
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SOCKET, eventually, login, success
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_credential_setup import attempts, online
from test_rust_lifecycle import wait_disconnected
from test_rust_retry_authority import lose
from test_rust_transport_start import Transport
from test_rust_vault import record


class Endpoint(Transport):
    """Observe the durable state *at receipt*, before sending a simulated response."""

    def __init__(self, root):
        super().__init__(root, "rpc")
        self.claims = []
        self.target = None
        self.state = None

    async def command(self, process):
        if shlex.split(process.command or "") == shlex.split(LINUX_DAEMON_START_COMMAND):
            # A separate connection can only observe a committed claim.
            with closing(sqlite3.connect(self.state.as_uri() + "?mode=ro", uri=True)) as reader:
                reader.row_factory = sqlite3.Row
                claim = record(reader, "target_recovery", self.target)
                active = attempts(reader, self.target)
                self.claims.append(
                    (
                        claim["generation"],
                        claim["operation_id"],
                        claim["start_claimed"],
                        active.get(claim["operation_id"]),
                    )
                )
        # The fixture rejects PTYs and unrecognized commands. It only writes
        # synthetic bytes, including for the allowlisted probe and start.
        await super().command(process)

    async def enroll(self, owner, path):
        ready = success(await owner.post(ENROLL, json=self.enrollment(True)))
        self.target = ready["targetId"]
        self.state = path
        self.base = "targets/" + self.target
        policy = dict(
            policy="enabled",
            expectedRevision=ready["recoveryRevision"],
            connectionEpoch=ready["connectionEpoch"],
        )
        self.live = success(await owner.post(self.base + "/recovery", json=policy))
        check(self.live["recoveryPolicy"] == "enabled" and not self.commands, "healthy enrollment")

    async def interrupt(self, owner, stage):
        previous = len(self.claims)
        self.case = "revoke-" + stage
        self.paths.clear()
        self.paused.clear()
        self.release_command.clear()
        await lose(self, owner, self.live)
        await asyncio.wait_for(self.paused.wait(), 8)
        status = success(await owner.get(self.base + "/status"))
        self.operation = status["operationId"]
        check(self.operation.startswith("recovery-") and status["state"] == "connecting", "active retry")
        if stage == "start":
            check(
                len(self.claims) == previous + 1
                and self.claims[-1][0]
                and self.claims[-1][1:] == (self.operation, 1, (None, None)),
                "exact recovery already claimed before startup",
            )
        else:
            check(self.commands == ["probe"] and not self.claims, "no claim without probe evidence")

    def validate(self):
        check(
            not self.unexpected
            and not self.responses
            and not self.calls("thread/resume")
            and not self.calls("turn/start")
            and all(path == SOCKET for path in self.paths),
            "only fixed fixture endpoints",
        )
        generations = {claim[0] for claim in self.claims}
        check(len(self.claims) == len(generations) == self.commands.count("start"), "no startup replay")


def pins(root, hosts):
    path = root / "known_hosts"
    path.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
    path.chmod(0o600)


async def concurrent(owner, db, hosts):
    # An explicit reconnect during verification must observe the active
    # operation, without admitting a second transport or claiming its start.
    async def reuse(host):
        view = success(await owner.post(host.base + "/reconnect", json={"operationId": str(uuid4())}))
        check(view["operationId"] == host.operation and len(host.auth) == 2, "single attempt")
        plan = record(db, "target_recovery", host.target)
        check(plan["operation_id"] == host.operation, "recovery operation retained")
        if host.claims:
            check(plan["generation"] == host.claims[0][0] and plan["start_claimed"] == 1, "claim retained")

    await asyncio.gather(*(reuse(host) for host in hosts))


async def failure(db, host, expected):
    async def settled():
        result = attempts(db, host.target)[host.operation]
        return result if any(result) else None

    result = await eventually(settled, seconds=8)
    check(result == (None, expected), ("failed operation", expected, result[1]))
    await wait_disconnected(host)


async def guard_and_flap(owner, db, hosts):
    before, after, rapid, changed = hosts
    await asyncio.gather(*(host.interrupt(owner, "probe" if host is before else "start") for host in hosts))
    await concurrent(owner, db, hosts)
    check(not record(db, "target_recovery", before.target)["start_claimed"], "no claim before proof")
    db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (before.target,))
    db.execute("UPDATE approved_bindings SET enabled=0 WHERE target_id=?", (after.target,))
    changed.account = "other-native-account"
    rapid.case = "unknown"  # command channel closes without an exit status
    for host in hosts:
        host.release_command.set()
    await asyncio.gather(
        failure(db, before, "authorization_changed"),
        failure(db, after, "authorization_changed"),
        failure(db, changed, "codex_account_changed"),
    )
    check(before.commands == ["probe"] and after.commands == ["probe", "start"], "claim boundary")
    check(before.paths == after.paths == [SOCKET], "revocation prevented reopening")
    check(not record(db, "target_recovery", before.target)["start_claimed"], "claim not consumed")
    print("PASS concurrent verification, revoked before/after start and changed native identity", flush=True)
    rapid.live = await online(owner, rapid.base)
    check(
        rapid.live["operationId"] == rapid.operation and rapid.paths == [SOCKET, SOCKET],
        "unknown exit requires a fresh socket and directory",
    )
    durable = record(db, "target_recovery", rapid.target)
    check(
        durable["generation"] == rapid.claims[0][0] and durable["start_claimed"] == 1,
        "claim survives brief availability",
    )
    rapid.case = "unavailable"
    rapid.paths.clear()
    await lose(rapid, owner, rapid.live)
    await no_replay(db, rapid)
    print("PASS rapid second outage retains the first startup claim", flush=True)

    # An explicit connection may verify the changed identity but cannot
    # silently transfer the old account's automatic recovery authorization.
    changed.case = "rpc"
    request = {"operationId": str(uuid4())}
    success(await owner.post(changed.base + "/reconnect", json=request))
    current = await online(owner, changed.base)
    plan = record(db, "target_recovery", changed.target)
    check(
        current["operationId"] == request["operationId"]
        and current["recoveryPolicy"] == plan["policy"] == "enabled"
        and plan["operation_id"] is None,
        "explicit identity change cannot inherit a recovery grant",
    )
    await stopped(owner, changed.base, current["connectionEpoch"])
    await wait_disconnected(changed)
    request = {"operationId": str(uuid4())}
    success(await owner.post(changed.base + "/reconnect", json=request))
    second = await online(owner, changed.base)
    paused = record(db, "target_recovery", changed.target)
    check(
        second["operationId"] == request["operationId"]
        and paused["operation_id"] is None
        and paused["binding_digest"] == plan["binding_digest"],
        "a second manual login cannot transfer the grant either",
    )
    policy = dict(
        policy="enabled",
        expectedRevision=second["recoveryRevision"],
        connectionEpoch=second["connectionEpoch"],
    )
    enabled = success(await owner.post(changed.base + "/recovery", json=policy))
    active = record(db, "target_recovery", changed.target)
    check(
        active["operation_id"] == request["operationId"]
        and active["binding_digest"] != paused["binding_digest"]
        and active["revision"] == enabled["recoveryRevision"] == paused["revision"] + 1,
        "only a new explicit policy grants the current native account",
    )
    print("PASS two manual logins cannot transfer recovery, explicit reauthorization succeeds", flush=True)


async def no_replay(db, host):
    async def resumed():
        return [
            result
            for op, result in attempts(db, host.target).items()
            if op.startswith("recovery-") and op != host.operation and any(result)
        ]

    result = await eventually(resumed, seconds=10)
    check(result == [(None, "ssh_socket_unavailable")], "missing socket reported without restart")
    row = record(db, "target_recovery", host.target)
    check(
        row["generation"] == host.claims[0][0]
        and row["start_claimed"] == 1
        and len(host.claims) == 1
        and len(host.auth) == 3
        and host.paths == [SOCKET],
        "same outage and one startup command",
    )


async def restart(service, root, hosts, url):
    pending, changed = hosts
    with service() as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        async with login(url, cert.parent, initial) as owner:
            await rotate(owner, initial, secrets.token_urlsafe(24))
            for host in hosts:
                await host.enroll(owner, path)
            await asyncio.gather(*(host.interrupt(owner, "start") for host in hosts))
            await concurrent(owner, db, hosts)
            # Leave the service while the synthetic SSH peer withholds both
            # responses. No endpoint can infer whether its start took effect.
    for host in hosts:
        host.release_command.set()
        await wait_disconnected(host)
        host.case = "unavailable"
        host.paths.clear()
    changed.write_pin(False)
    pins(root, hosts)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        for host in hosts:
            plan = record(db, "target_recovery", host.target)
            check(
                plan["start_claimed"]
                and plan["operation_id"] == host.operation
                and plan["generation"] == host.claims[0][0],
                "unknown startup claim persists at rest",
            )
        with service() as (_, _, reopened):
            check(reopened == path, "same isolated profile")
            # No new login or HTTP read initiates the restart recovery.
            await no_replay(db, pending)
            await asyncio.sleep(0.25)
            check(
                not changed.paths and len(changed.auth) == 2 and len(attempts(db, changed.target)) == 2,
                "changed fixed host binding cannot resume",
            )
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS unknown startup at shutdown, cold recovery without replay and changed host pin", flush=True)


async def stable(owner, host):
    for attempt in range(2):
        await host.interrupt(owner, "start")
        host.release_command.set()
        host.live = await online(owner, host.base)
        check(host.live["operationId"] == host.operation and host.paths == [SOCKET, SOCKET], "verified start")
        if attempt == 0:
            # Real elapsed time, without rewriting the verification clock.
            await asyncio.sleep(31)
            current = await online(owner, host.base)
            check(current["connectionEpoch"] == host.live["connectionEpoch"], "uninterrupted 31s")
    check(
        host.claims[0][0] != host.claims[1][0]
        and host.claims[0][1] != host.claims[1][1]
        and host.commands == ["probe", "start", "probe", "start"],
        "one startup per distinct outage",
    )
    print("PASS 31 seconds continuously online permits a new generation and one fresh start", flush=True)


async def run(root, binary, dist, case):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with AsyncExitStack() as stack:
        count = {"restart": 2, "stable": 1, "guard": 4}[case]
        hosts = [Endpoint(root / str(i)) for i in range(count)]
        for host in hosts:
            await stack.enter_async_context(host.serve())
        pins(root, hosts)
        if case == "restart":
            await restart(service, root, hosts, url)
        else:
            with (
                service() as (initial, cert, path),
                closing(sqlite3.connect(path, isolation_level=None)) as db,
            ):
                db.row_factory = sqlite3.Row
                async with login(url, cert.parent, initial) as owner:
                    await rotate(owner, initial, secrets.token_urlsafe(24))
                    for host in hosts:
                        await host.enroll(owner, path)
                    if case == "stable":
                        await stable(owner, hosts[0])
                    else:
                        await guard_and_flap(owner, db, hosts)
        for host in hosts:
            host.validate()
    print("PASS", "Rust" if binary else "Python", case, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit for Python only")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument(
        "--case",
        choices=("restart", "guard", "stable"),
        action="append",
        help="Default: guard and restart. Stable adds a real 31-second online interval.",
    )
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        for case in args.case or ("guard", "restart"):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
    finish()
