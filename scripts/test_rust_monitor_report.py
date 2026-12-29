"""P6-03/04 F24-034..041. Disposable Rust monitor, private flock and loopback WSS only."""

import argparse
import asyncio
from contextlib import closing, suppress
from datetime import UTC, datetime, timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import subprocess
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from rust_cli import free_port, start
from rust_fixture import TURN, eventually
from test_rust_installed import DB, STAMP, profile
from test_rust_intent import IntentHost
from test_rust_key_status import check, isolated
from test_rust_workspace_events import attach, changed, version
from test_rust_workspace_frames import count, first, message, stream
from test_rust_workspace_frames import profile as workspace

SNAPSHOT = "operational-central.json"
LOCK = "rust-server.lock"
COUNTERS = {
    "eventStreams",
    "stalledStreams",
    "stalledFeeds",
    "eventSendFailures",
    "onlineTargets",
    "connectingTargets",
    "degradedTargets",
    "inFlightReads",
    "staleScans",
    "degradedScans",
    "scanRecoveries",
    "nativeAttachments",
    "pendingDuringAttach",
    "resolvedRequests",
    "transcriptResets",
    "threadCleanupRetries",
    "threadCleanupFailed",
}
FIELDS = {
    "alerts",
    "live",
    "ready",
    "instanceLock",
    "runtime",
    "failedTargets",
    "unknownOperations",
    "certificateRemainingSeconds",
    "backupAgeSeconds",
}


async def observation(state, predicate):
    async def observed():
        path = state / SNAPSHOT
        if not path.exists():
            return None
        sample = json.loads(path.read_bytes())
        check(path.stat().st_mode & 0o777 == 0o600, "observation privacy")
        check(set(sample) == COUNTERS | {"pid", "version", "observedAt"}, "observation fields")
        check(sample["version"] == 1 and sample["pid"] > 0, "observation metadata")
        check(all(type(sample[key]) is int and sample[key] >= 0 for key in COUNTERS), "counts")
        return sample if predicate(sample) else None

    return await eventually(observed, seconds=32)


async def event_failure(root, binary, dist):
    # A five-second transport timeout retires a blocked page before the ten-second
    # stall threshold. Check that loss through the counter, separately from a
    # synthetic stalled page/feed in the monitor tests below.
    async with (
        IntentHost(root).listen() as host,
        workspace(root, binary, dist, free_port()) as (owner, _, _, state, _),
    ):
        initial = await observation(state, lambda s: s["eventStreams"] == 0)
        _, scope = await attach(host, owner)
        async with stream(owner, state) as fast, stream(owner, state) as slow:
            baseline = version(await first(fast), scope)
            version(await first(slow), scope)
            await count(owner, 2)
            slow.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            slow.transport.pause_reading()
            try:
                await host.emit("item/agentMessage/delta", turnId=TURN, itemId="answer", delta="界" * 27000)
                await host.broadcast({"method": "account/rateLimits/updated", "params": {}})
                await changed(fast, scope, baseline + 1)
                # Each explicit subscription must produce a fresh, bounded snapshot.
                # Fill only the paused reader's window while the shared feed runs.
                for seq in range(1, 129):
                    await slow.send(message(dict(type="transcript.subscribe", subscription=seq, scope=scope)))
                await asyncio.sleep(1)
                await host.broadcast({"method": "account/rateLimits/updated", "params": {}})
                await changed(fast, scope, baseline + 2)
                since = time.time()
                sample = await observation(
                    state,
                    lambda s: (
                        s["eventSendFailures"] > initial["eventSendFailures"]
                        and s["eventStreams"] == 1
                        and s["observedAt"] >= since + 10
                    ),
                )
                check(sample["onlineTargets"] == 1, "other reader lost its target")
                check(sample["stalledStreams"] == sample["stalledFeeds"] == 0, "idle stream false alarm")
                await host.broadcast({"method": "account/rateLimits/updated", "params": {}})
                await changed(fast, scope, baseline + 3)
                await count(owner, 1)
            finally:
                slow.transport.abort()
        await count(owner, 0)
        check(not host.calls("turn/start") and not host.responses, "unexpected native writes")
    print("PASS F24-034 paused WSS send failure, advancing native feed, healthy idle peer and release")


def inventory(state):
    contents = {}
    for path in state.rglob("*"):
        info = path.lstat()
        data = None
        if path.is_symlink():
            data = path.readlink()
        elif path.is_file():
            data = sha256(path.read_bytes()).digest()
        contents[path.relative_to(state)] = (info.st_ino, info.st_mode, info.st_mtime_ns, data)
    return contents


def command(binary, state, *args):
    result = subprocess.run(
        [binary, "monitor", "--data-dir", state, *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        umask=0o077,
        timeout=10,
    )
    for secret in (os.fsencode(state), b"private-fixture", b"ssh_authentication", b'"pid"', b"127.0.0.1"):
        check(secret not in result.stdout + result.stderr, "monitor leaked private data")
    return result


def monitor(binary, state, alerts, *options, running=False):
    before = None if running else inventory(state)
    result = command(binary, state, *options)
    if before is not None:
        after = inventory(state)
        changes = sorted(str(p) for p in before.keys() | after.keys() if before.get(p) != after.get(p))
        check(after == before, ("monitor modified its input", changes))
    check(result.returncode == int(bool(alerts)), "incorrect monitor exit")
    check(not result.stderr, "unexpected operational diagnostics")
    data = json.loads(result.stdout)
    check(set(data) == {"reports"} and len(data["reports"]) == 1, "report envelope")
    row = data["reports"][0]
    check(set(row) == FIELDS, "report fields")
    check(sorted(row["alerts"]) == sorted(alerts), "unexpected alert categories")
    if row["runtime"] is not None:
        check(set(row["runtime"]) <= COUNTERS | {"ageSeconds"}, "runtime field disclosure")
    return row


def backup_shape(parent, stamp):
    directory = parent / f"central-{stamp}"
    directory.mkdir(mode=0o700, parents=True)
    for name in (DB, "manifest.json", "key-envelope", "rust-snapshot.json", DB + ".personal.sqlite3"):
        (directory / name).touch(mode=0o600)
    return directory


def freshness(binary, root, state):
    directory = root / "private-backups"
    directory.mkdir(mode=0o700)
    now = time.time_ns()
    stale = backup_shape(directory, now - 90 * 3600_000_000_000)
    backup_shape(directory, now + 86400_000_000_000)
    backup_shape(directory, now).rename(directory / ".backup-pending")
    backup_shape(directory, now - 1).chmod(0o755)
    (backup_shape(directory, now - 2) / "manifest.json").chmod(0o644)
    (backup_shape(directory, now - 3) / "key-envelope").unlink()
    (backup_shape(directory, now - 4) / (DB + ".personal.sqlite3")).unlink()
    (directory / f"central-{now - 5}").symlink_to(stale)
    unsafe = backup_shape(directory, now - 6) / DB
    unsafe.unlink()
    unsafe.symlink_to(stale / DB)
    flags = ("--backup-dir", directory)
    alert = ["backup_missing_or_stale"]
    before = inventory(directory)
    row = monitor(binary, state, alert, *flags, running=True)
    check(90 * 3600 <= row["backupAgeSeconds"] < 91 * 3600, "only the old snapshot is eligible")
    monitor(binary, state, [], *flags, "--backup-hours", "100", running=True)
    check(inventory(directory) == before, "backup files changed")
    stale.rename(directory / "central-123")
    check(monitor(binary, state, alert, *flags, running=True)["backupAgeSeconds"] is None, "empty set")
    backup_shape(directory, now - 300_000_000_000)
    check(300 <= monitor(binary, state, [], *flags, running=True)["backupAgeSeconds"] < 600, "recent")
    directory.chmod(0o755)
    monitor(binary, state, [*alert, "backup_unavailable"], *flags, running=True)
    directory.chmod(0o700)
    print("PASS F24-040/041 private set, thresholds, future, incomplete snapshots and exit status")


def live_service(binary, root, state):
    port = free_port()
    state.mkdir(mode=0o700)
    profile(state / "central.toml", port)
    config = profile(root / "bootstrap.toml", port, state.name)
    # Filename and privacy fixtures only, no backup or restore command.
    directory = root / "published"
    directory.mkdir(mode=0o700)
    backup_shape(directory, time.time_ns())
    with start(binary, config):
        asyncio.run(observation(state, lambda s: s["eventStreams"] == 0))
        freshness(binary, root, state)
        flags = ("--backup-dir", directory)
        row = monitor(binary, state, [], *flags, running=True)
        check(row["live"] and row["ready"] and row["instanceLock"] == "held", "live service")
        check(set(row["runtime"]) == COUNTERS | {"ageSeconds"}, "published counts")
        check(row["failedTargets"] == 0, "initial failures")
        check(row["unknownOperations"] == {"count": 0, "oldestAgeSeconds": None}, "initial operations")
        check(0 < row["certificateRemainingSeconds"] <= 365 * 86400, "certificate seconds")
        monitor(binary, state, ["backup_missing_or_stale"], running=True)
        monitor(
            binary, state, ["certificate_expiring_or_invalid"], *flags, "--cert-days", "3650", running=True
        )
    check(not (state / "backups").exists(), "created implicit backup directory")
    directory.rename(state / "backups")


def publish(state, **overrides):
    sample = dict.fromkeys(COUNTERS, 0)
    sample.update(
        version=1,
        pid=os.getpid(),
        observedAt=time.time(),
        eventStreams=2,
        eventSendFailures=9,
        scanRecoveries=4,
        nativeAttachments=7,
        threadCleanupFailed=1,
        unlisted="private-fixture",
    )
    sample.update(overrides)
    (state / SNAPSHOT).write_text(json.dumps(sample))
    return sample


async def not_ready(binary, state):
    requests = []

    async def respond(reader, writer):
        try:
            request = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 3)
            ready = request.startswith(b"GET /api/v2/health/ready ")
            live = request.startswith(b"GET /api/v2/health/live ")
            check(live or ready, "unexpected probe")
            requests.append("live" if live else "ready")
            status, body = (b"503 Busy", b'{"status":"ready"}') if ready else (b"200 OK", b'{"status":"ok"}')
            writer.write(b"HTTP/1.1 " + status + b"\r\nConnection: close\r\n\r\n" + body)
            await writer.drain()
        finally:
            writer.close()
            with suppress(ConnectionResetError):
                await writer.wait_closed()

    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(state / "tls.crt", state / "tls.key")
    async with await asyncio.start_server(respond, "127.0.0.1", 0, ssl=tls) as server:
        profile(state / "central.toml", server.sockets[0].getsockname()[1])
        row = await asyncio.to_thread(
            monitor,
            binary,
            state,
            ["service_not_ready", "instance_lock_mismatch", "runtime_observation_unavailable"],
        )
        check(row["live"] and not row["ready"] and row["instanceLock"] == "not_observed", "probe split")
        with (state / LOCK).open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            publish(state)
            row = await asyncio.to_thread(monitor, binary, state, ["service_not_ready"])
            check(row["instanceLock"] == "held" and row["runtime"]["eventStreams"] == 2, "matching owner")
    check(sorted(requests) == ["live", "live", "ready", "ready"], "both loopback probes required")


OFFLINE = ["service_unreachable", "runtime_observation_unavailable"]
HELD = ["service_unreachable", "instance_lock_mismatch"]


def observations(binary, state):
    path = state / SNAPSHOT
    row = monitor(binary, state, OFFLINE)
    check(row["instanceLock"] == "not_observed" and row["runtime"] is None, "stale process data")
    with (state / LOCK).open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for field, alert in (
            ("degradedTargets", "target_degraded"),
            ("stalledStreams", "event_delivery_stalled"),
            ("stalledFeeds", "event_delivery_stalled"),
            ("degradedScans", "session_scan_degraded"),
            ("staleScans", "session_scan_degraded"),
        ):
            publish(state, **{field: 1})
            monitor(binary, state, [*HELD, alert])
        sample = publish(state)
        recovered = monitor(binary, state, HELD)["runtime"]
        check({k: sample[k] for k in COUNTERS}.items() <= recovered.items(), "recovery counters")
        invalid = [*HELD, "runtime_observation_unavailable"]
        for edits in (
            {"version": 2},
            {"pid": os.getpid() + 1},
            {"observedAt": time.time() - 46},
            {"observedAt": time.time() + 60},
            {"onlineTargets": -1},
            {"staleScans": True},
            {"scanRecoveries": None},
            {"eventStreams": 1.5},
            {"inFlightReads": "private-fixture"},
        ):
            publish(state, stalledStreams=1, **edits)
            check(monitor(binary, state, invalid)["runtime"] is None, "invalid sample accepted")
        del sample["eventSendFailures"]
        for raw in [b"[]", b"{", b"\xff", json.dumps(sample).encode()]:
            path.write_bytes(raw)
            monitor(binary, state, invalid)
        publish(state)
        path.write_bytes(path.read_bytes().ljust(4096))
        monitor(binary, state, HELD)
        path.write_bytes(path.read_bytes() + b" ")
        monitor(binary, state, invalid)
        publish(state)
        path.chmod(0o640)
        monitor(binary, state, invalid)
        path.chmod(0o600)
        saved = path.rename(state / "saved")
        path.symlink_to(saved)
        monitor(binary, state, invalid)
        path.unlink()
        saved.rename(path)
    (state / LOCK).chmod(0o640)
    monitor(binary, state, [*OFFLINE, "instance_lock_unavailable"])
    (state / LOCK).chmod(0o600)
    print("PASS F24-035/036 live, readiness, flock mismatch, invalid observations, stall and recovery")


def seed(db):
    now = time.time()
    workspace_id, user_id = db.execute("SELECT workspace_id,user_id FROM memberships").fetchone()
    for target in ("failed", "manual", "changed", "recovered", "disabled", "never", "retired"):
        status = "disabled" if target == "disabled" else "unconfigured"
        kind = "local" if target == "retired" else "ssh"
        db.execute(
            "INSERT INTO targets(id,workspace_id,label,kind,status,created_at) VALUES(?,?,?,?,?,?)",
            (target, workspace_id, "private-fixture", kind, status, now),
        )
    db.executemany(
        "INSERT INTO connection_attempts(target_id,operation_id,created_at,error_code) VALUES(?,?,?,?)",
        [
            ("failed", "a", 1, "ssh_authentication"),
            ("failed", "b", 1, "ssh_authentication"),
            ("manual", "a", 1, "ssh_authentication"),
            ("manual", "b", 2, "manual_disconnect"),
            ("changed", "a", 1, "authorization_changed"),
            ("recovered", "a", 1, "ssh_authentication"),
            ("recovered", "b", 1, None),
            ("disabled", "a", 1, "ssh_authentication"),
            ("retired", "a", 1, "ssh_authentication"),
        ],
    )
    for index, (target, status, seconds, reviewed) in enumerate(
        [
            ("failed", "unknown", 90, None),
            ("manual", "unknown", 30, None),
            ("failed", "unknown", 3600, now),
            ("failed", "confirmed", 600, None),
            ("failed", "submitting", 400, None),
            ("failed", "awaiting_confirmation", 500, None),
            ("retired", "unknown", 1800, None),
        ]
    ):
        db.execute(
            """INSERT INTO central_operations
               (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,
                state,created_at,updated_at,reviewed_at)
               VALUES(?,?,?,?,'private-fixture','send','private-fixture',?,?,?,?)""",
            (target, workspace_id, user_id, str(index), status, now - seconds, now - seconds, reviewed),
        )


def ledgers(binary, state):
    path = state / DB
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        seed(db)
    alerts = [*OFFLINE, "target_connection_failed", "unknown_operations_pending"]
    row = monitor(binary, state, alerts)
    check(row["failedTargets"] == 1, "unexpected failure count")
    pending = row["unknownOperations"]
    check(set(pending) == {"count", "oldestAgeSeconds"}, "ledger fields")
    check(pending["count"] == 2 and 90 <= pending["oldestAgeSeconds"] < 120, "unreviewed age")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE central_operations SET reviewed_at=? WHERE state='unknown'", (time.time(),))
        db.execute("INSERT INTO connection_attempts VALUES('failed','c',3,4,NULL)")
    monitor(binary, state, OFFLINE)
    clean = path.read_bytes()
    failed = "target_failures_unavailable"
    unknown = "operations_unavailable"
    for query, errors in (
        ("DROP TABLE connection_attempts", [failed]),
        ("DROP TABLE central_operations", [unknown]),
        ("PRAGMA application_id=1", [failed, unknown]),
        ("PRAGMA user_version=26", [failed, unknown]),
    ):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(query)
        row = monitor(binary, state, [*OFFLINE, *errors])
        check((row["failedTargets"] is None) == (failed in errors), "failure counter unavailable")
        check((row["unknownOperations"] is None) == (unknown in errors), "operations unavailable")
        path.write_bytes(clean)
    unavailable = [*OFFLINE, failed, unknown]
    for name in (STAMP, DB):
        entry = state / name
        saved = entry.rename(state / "saved")
        monitor(binary, state, unavailable)
        entry.symlink_to(saved)
        monitor(binary, state, unavailable)
        entry.unlink()
        saved.rename(entry)
    with closing(sqlite3.connect(path)) as db:
        check(db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",), "WAL fixture")
        db.execute("UPDATE central_operations SET reviewed_at=NULL WHERE operation_id='0'")
        db.commit()
        db.execute("UPDATE central_operations SET reviewed_at=NULL WHERE operation_id='1'")
        pending = monitor(binary, state, [*OFFLINE, "unknown_operations_pending"])["unknownOperations"]
        check(pending["count"] == 1 and db.in_transaction, "committed WAL view lost")
    # A standalone WAL header must never induce creation of a new -shm/-wal pair.
    monitor(binary, state, unavailable)
    path.write_bytes(clean)
    print("PASS F24-037/038 latest failures, unreviewed SSH writes, independent faults and read-only WAL")


def certificates(binary, state):
    path = state / "tls.crt"
    original = path.read_bytes()
    key = serialization.load_pem_private_key((state / "tls.key").read_bytes(), password=None)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "private-fixture")])
    now = datetime.now(UTC)
    invalid = [*OFFLINE, "certificate_expiring_or_invalid"]
    for start_days, end_days in ((-1, 3), (1, 100), (-3, -1)):
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(1)
            .not_valid_before(now + timedelta(days=start_days))
            .not_valid_after(now + timedelta(days=end_days))
            .sign(key, hashes.SHA256())
        )
        path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        remaining = monitor(binary, state, invalid)["certificateRemainingSeconds"]
        check(abs(remaining - end_days * 86400) < 30, "certificate lifetime")
        if end_days == 3:
            monitor(binary, state, OFFLINE, "--cert-days", "2")
            monitor(binary, state, OFFLINE, "--certificate-days", "1")
    path.write_bytes(b"private-fixture")
    row = monitor(binary, state, [*OFFLINE, "certificate_unavailable"])
    check(row["certificateRemainingSeconds"] is None, "malformed certificate returned lifetime")
    path.write_bytes(original)
    print("PASS F24-039 thresholds, future, expired and unavailable certificate")


def exercise(binary, root):
    state = root / "private-fixture"
    live_service(binary, root, state)
    asyncio.run(not_ready(binary, state))
    observations(binary, state)
    ledgers(binary, state)
    certificates(binary, state)
    for flag, limit in (("--cert-days", 3650), ("--certificate-days", 3650), ("--backup-hours", 87600)):
        for value in ("0", str(limit + 1)):
            result = command(binary, state, flag, value)
            check(result.returncode == 2 and not result.stdout, "argument error")
    (state / "central.toml").write_text("invalid='private-fixture'")
    result = command(binary, state)
    check(result.returncode == 1 and not result.stderr, "configuration exit")
    check(json.loads(result.stdout) == {"alerts": ["configuration_unavailable"]}, "configuration error")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--events-only", action="store_true", help="Only exercise the F24-034 producer.")
    args = parser.parse_args()
    candidate = args.binary.resolve(strict=True)
    if not args.events_only:
        with isolated() as root:
            exercise(candidate, root)
    with isolated() as root:
        asyncio.run(event_failure(root, candidate, args.dist.resolve(strict=True)))
