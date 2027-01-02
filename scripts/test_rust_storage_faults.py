"""F23-043/058. Recover lost final writes on two disposable loopback SSH targets."""

import argparse
import asyncio
from contextlib import closing, contextmanager
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Host, Target, refused
from test_rust_delivery import disconnect, masked
from test_rust_write_queue import unavailable


@contextmanager
def fault(target, stage):
    # Only one target fails. In particular, the other target's journal writes
    # can succeed even while all new native dispatches must be blocked.
    ident = str(UUID(target.id))
    when = {
        "insert": f"INSERT ON central_operations WHEN NEW.target_id='{ident}'",
        "update": f"""UPDATE OF state ON central_operations
            WHEN OLD.target_id='{ident}' AND OLD.state='submitting'""",
        "audit": f"""INSERT ON audit WHEN NEW.outcome IN ('confirmed','unknown')
            AND NEW.operation_id IN (SELECT operation_id FROM central_operations WHERE target_id='{ident}')""",
    }[stage]
    target.db.execute(f"""CREATE TRIGGER fail_journal BEFORE {when}
        BEGIN SELECT RAISE(ABORT,'synthetic storage failure'); END""")
    try:
        yield
    finally:
        target.db.execute("DROP TRIGGER fail_journal")


def resumes(target, index):
    return sum(call["threadId"] == target.host.threads[index] for call in target.host.calls("thread/resume"))


def audit(target, body):
    rows = target.db.execute(
        "SELECT outcome FROM audit WHERE operation_id=? ORDER BY id", (body["operationId"],)
    )
    return [row[0] for row in rows]


async def confirmed(target, index, body):
    value = success(await target.resume(index, body))
    check(value["state"] == "confirmed" and resumes(target, index) == 1, "expected one real resume")


async def stranded(target, index):
    body = target.body()
    unavailable(await target.resume(index, body))
    check(target.row(body)["state"] == "submitting", "missing pre-dispatch claim")
    check(audit(target, body) == ["submitting"], "partial transition")
    check(resumes(target, index) == 1, "native submission missing or repeated")
    return body


async def blocked(target, index):
    body = target.body()
    unavailable(await target.resume(index, body))
    check(target.row(body) is None and not audit(target, body), "admission despite unresolved failure")
    check(not resumes(target, index), "unexpected native call")
    return body


async def registration(a, b):
    with fault(a, "insert"):
        first = await blocked(a, 0)
        await confirmed(b, 0, b.body())
    await confirmed(a, 0, first)
    print("PASS rolled-back registration, unrelated target unaffected, explicit retry", flush=True)


async def cross_target(a, b):
    pending = b.body(cwd=b.host.cwd)
    with fault(a, "update"):
        # B has already been admitted when A loses its final receipt. B must
        # check shared storage again after directory lookup, before thread/start.
        async with b.host.hold("fs/getMetadata", [b.create(pending)]) as tasks:
            check(success(await b.client.get(b.record(pending)))["state"] == "submitting", "live executor")
            first = await stranded(a, 1)
            unavailable(await a.resume(1, first))
            await blocked(a, 8)
            deferred = await blocked(b, 1)
            reply = await a.client.get(a.record(first))
            check(reply.status_code == 503, "unrecoverable receipt disclosed")
            error = reply.json()
            check(
                set(error) == {"code", "detail", "requestId"}
                and error["code"] == "HTTP_503"
                and error["detail"] == "Codex RC 数据服务暂不可用。"
                and UUID(error["requestId"]).version == 4,
                "unsafe read error",
            )
        check(success(tasks[0].result())["state"] == "rejected", "admitted preflight did not stop")
        check(not b.host.calls("thread/start"), "creation passed final storage check")
        check(resumes(a, 1) == 1 and a.row(first)["state"] == "submitting", "replayed during fault")
    path = a.record(first)
    unknown = success(await a.client.get(path))
    check(unknown["state"] == "unknown" and not unknown["reviewed"], "invented confirmation")
    check(
        unknown["operationId"] == first["operationId"] and unknown["threadId"] == a.host.threads[1],
        "wrong recovered operation",
    )
    check(success(await a.resume(1, first)) == unknown, "original ID replay")
    refused(await a.resume(1, a.body()), "WRITE_REJECTED")
    check(audit(a, first) == ["submitting", "unknown"], "unreviewed transitions")
    for _ in range(2):
        reviewed = success(await a.client.post(path + "/review"))
        check(reviewed["state"] == "unknown" and reviewed["reviewed"], "review changed delivery")
    check(audit(a, first) == ["submitting", "unknown", "success"], "non-idempotent review")
    check(resumes(a, 1) == 1, "replayed by review")
    await confirmed(b, 1, deferred)
    print("PASS cross-target stop, final dispatch check, exact recovery and one review", flush=True)


async def admission(a, b):
    with fault(a, "audit"):
        first = await stranded(a, 2)
        second = await blocked(b, 2)
    # No receipt GET after repair. Admission on B must reconcile A first.
    await confirmed(b, 2, second)
    check(
        a.row(first)["state"] == "unknown" and audit(a, first) == ["submitting", "unknown"],
        "missing pre-admission recovery",
    )
    check(success(await a.resume(2, first))["state"] == "unknown" and resumes(a, 2) == 1, "audit replay")
    print("PASS a recovered audit store permits new admission without a receipt GET", flush=True)


async def reads(target):
    for index, route in [(3, "/operations"), (4, "/operation-history")]:
        with fault(target, "update"):
            first = await stranded(target, index)
        query = {"threadId": target.host.threads[index]}
        rows = success(await target.client.get(target.base + route, params=query))["items"]
        check(
            len(rows) == 1
            and rows[0]["operationId"] == first["operationId"]
            and rows[0]["state"] == "unknown",
            "missing read-time recovery",
        )
        check(
            audit(target, first) == ["submitting", "unknown"] and resumes(target, index) == 1, "read replay"
        )

    with fault(target, "update"):
        first = await stranded(target, 5)
        await disconnect(target)
    path = target.record(first)
    masked(await target.client.get(path), first)
    check((await target.client.post(path + "/review")).status_code == 404, "offline review")
    check(audit(target, first) == ["submitting", "unknown"] and resumes(target, 5) == 1, "offline recovery")
    print("PASS recent, history and redacted offline exact reads recover stranded claims", flush=True)


async def run(root, binary, dist):
    print("Rust" if binary else "Python", flush=True)
    port = free_port()
    async with Host(root / "first").listen() as first, Host(root / "second").listen() as second:
        hosts = (first, second)
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                a, b = [
                    Target(actor, host, db, success(await actor.post(ENROLL, json=host.enrollment(False))))
                    for host in hosts
                ]
                await registration(a, b)
                await cross_target(a, b)
                await admission(a, b)
                await reads(a)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
                for host in hosts:
                    check(not host.calls("thread/start") and not host.calls("turn/start"), "unexpected start")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
