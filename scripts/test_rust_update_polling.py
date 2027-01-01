"""F24-020/021 and browser side of F24-132. BINARY --dist frontend/dist [--case NAME].

Stock workbenches, real loopback HTTPS/WSS and a virtual renderer clock. No system
timer is enabled. Explicit checks and installs stay in the synthetic mailbox.
"""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager, closing
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import sys
import tempfile
from traceback import extract_tb
from unittest.mock import patch

CASES = {
    "cadence": "F24-020,F24-132(browser-only)",
    "manual": "F24-020,F24-132(browser-only)",
    "access": "F24-020",
    "network": "F24-021",
    "restart": "F24-021",
    "planned": "F24-021",
    "expired": "F24-021",
    "revoked": "F24-021",
}
SWITCH = {"restart", "planned", "expired", "revoked"}
ACTIONS = {"cadence": ["install"], "manual": ["configure", "check"]}


@asynccontextmanager
async def packaged_reference(root, port, dist, restart):
    """Use the existing notice fixture's packaging metadata in a private child."""
    from test_rust_notice import REFERENCE

    state = root / "reference"
    state.mkdir(mode=0o700, exist_ok=restart)
    initial = "" if restart else secrets.token_urlsafe(24)
    program = root / "codex-rc"
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-B",
        "-s",
        "-P",
        "-c",
        REFERENCE,
        program,
        cwd=state,
        env=dict(
            os.environ,
            PYTHONPATH="/src/backend:/src/scripts:/deps",
            LD_LIBRARY_PATH="/opt/python/lib:/opt/sqlite",
        ),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        options = dict(remember_days=30, external_origin=False, public_registration=False)
        proc.stdin.write(json.dumps([port, initial, str(dist), "manual", {}, options]).encode() + b"\n")
        await proc.stdin.drain()
        if await asyncio.wait_for(proc.stdout.readline(), 25) != b"ready\n":
            raise RuntimeError("Reference startup failed")
        yield initial, state / "tls.crt", state / "central.sqlite3"
    finally:
        proc.stdin.close()
        try:
            if await asyncio.wait_for(proc.wait(), 12):
                raise RuntimeError("Reference shutdown failed")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()


class Services:
    def __init__(self, root, binary, dist, case):
        from rust_cli import free_port

        self.root, self.binary, self.dist, self.case = root, binary, dist, case
        self.port = free_port()
        if self.port in (7002, 8001) or self.port < 1024:
            raise RuntimeError("Ephemeral loopback port required")
        self.url = f"https://127.0.0.1:{self.port}"
        self.program = root / "codex-rc"
        self.running = AsyncExitStack()
        self.stopped = self.resumed = False
        (root / "known_hosts").touch(mode=0o600)
        if binary and case in SWITCH:
            # Only a private copy may receive a hard link and transaction marker.
            shutil.copyfile(binary, self.program)
            self.program.chmod(0o700)
        elif not binary:
            self.program.touch(mode=0o600)
            (root / "windows").touch(mode=0o600)

    async def start(self, restart=False):
        from rust_diff import check, start_rust
        from test_rust_windows_fixture import service

        if self.binary:
            exe = self.program if self.case in SWITCH else self.binary
            # Keep the Python observer able to acknowledge the WebSocket close
            # while the synchronous CLI fixture waits for the Rust process.
            process = ExitStack()
            self.running.push_async_callback(asyncio.to_thread, process.close)
            started = process.enter_context(start_rust(self.root, self.port, exe))
        elif self.case in SWITCH:
            started = await self.running.enter_async_context(
                packaged_reference(self.root, self.port, self.dist, restart)
            )
        else:
            check(Path("/dist").samefile(self.dist), "Reference frontend")
            started = await self.running.enter_async_context(service(self.root, self.port, False))
        initial, cert, db = started
        check(db.resolve().is_relative_to(self.root) and db.is_file(), "Private database")
        scope = (db.resolve(), db.stat().st_ino, cert.read_bytes())
        if restart:
            check(self.scope == scope, "Restarted scope")
            self.resumed = True
        self.scope = scope
        self.state, self.database = cert.parent, db
        return initial

    async def stop(self, admin, owner):
        from codex_rc.__main__ import _staged_update
        from rust_diff import check
        from test_rust_device_switch import device, sessions
        from test_rust_notice import stage
        from test_rust_workspace_frames import first, stream
        from websockets.exceptions import ConnectionClosed

        check(self.case in SWITCH and not self.stopped, "One private stop")
        planned = self.case != "restart"
        async with stream(admin, self.state) as observer:
            check(await first(observer) == {}, "Observer stream")
            stage(self.program, "prepared" if planned else "ordinary", secrets.token_hex(16))
            check(_staged_update(self.program) == planned, "Transaction identity")
            if self.case == "revoked":
                with closing(sqlite3.connect(self.database, isolation_level=None)) as db:
                    targets = sessions(db, owner) - {device(admin)}
                    check(len(targets) == 1, "One browser device")
                    check(
                        db.execute(
                            "UPDATE devices SET revoked_at=unixepoch() WHERE id=?", (targets.pop(),)
                        ).rowcount
                        == 1,
                        "Device revoked",
                    )
            # Observe the full close on a second authenticated connection. The
            # browser closes its side as soon as it sees service.updating.
            await self.running.aclose()
            self.stopped = True
            messages = []
            try:
                async with asyncio.timeout(8):
                    while True:
                        messages.append(json.loads(await observer.recv()))
            except ConnectionClosed as closed:
                close = closed.rcvd
            expected = [{"type": "service.updating", "schemaVersion": 2}] if planned else []
            self.observer = dict(notices=len(messages), code=close.code if close else None)
            self.valid = (
                messages == expected and close is not None and close.code == 1012 and not close.reason
            )
            if not self.valid:
                print("Unexpected observer frames", self.case, self.observer, flush=True)
        stage(self.program, "ordinary", "")


async def exercise(root, binary, dist, node, case, offline_recheck):
    import rust_contract
    from codex_rc.server import updates
    from rust_diff import check
    from rust_fixture import login, success
    from test_rust_accounts import rotate
    from test_rust_update_access import policy, SESSION, UPDATES
    from test_rust_update_flows import ENDPOINT, Mailbox, STABLE, NEW_STABLE
    from test_rust_workspace_frames import count

    service = Services(root, binary, dist, case)
    async with AsyncExitStack() as stack:
        if not binary and case not in SWITCH:
            wake = stack.enter_context(patch.object(updates, "wake_updater", return_value=None))
        stack.push_async_callback(service.running.aclose)
        initial = await service.start()
        admin = await stack.enter_async_context(login(service.url, service.state, initial))
        password = secrets.token_urlsafe(24)
        owner = (await rotate(admin, initial, password))["user"]["id"]
        box = Mailbox(admin, owner, service.state, binary)
        actions = list(ACTIONS.get(case, ()))
        check((await box.view())["latest"] == STABLE, "Private candidate")

        def snapshot(path):
            info = path.stat()
            check(not path.is_symlink() and info.st_mode & 0o777 == 0o600, "Private mailbox")
            return (info.st_ino, info.st_mtime_ns, path.read_bytes())

        expected_job = None
        cache = snapshot(box.cache)
        streams = []

        def unmodified():
            job = snapshot(box.job) if box.job.exists() else None
            check(job == expected_job and snapshot(box.cache) == cache, "Read changed mailbox")

        async def handle(event):
            nonlocal expected_job, cache
            if "request" in event:
                check(actions and event["request"]["action"] == actions[0], "Unexpected POST")
                actions.pop(0)
                check(snapshot(box.cache) == cache, "Queue changed release cache")
                await box.posted(event)
                if box.jobs:
                    expected_job = snapshot(box.job)
                return
            unmodified()
            step = event["step"]
            if step in ("stream", "detached"):
                expected = int(step == "stream")
                check(expected or case in {"revoked", "access", "network"}, "Detached stream coverage")
                await count(admin, expected)
                streams.append(expected)
            elif step in ("grant", "withdraw"):
                check(case == "access", "Policy scope")
                allowed = step == "grant"
                policy(service.state, binary, [owner] if allowed else [], managed=True, policyVersion=2)
                identity = success(await admin.get(SESSION))
                check(
                    identity["authenticated"] and identity.get("manageUpdates", False) is allowed,
                    "H027 capability",
                )
                response = await admin.get(UPDATES)
                check(
                    response.status_code == (200 if allowed else 403) and "x-rc-stub" not in response.headers,
                    "H006 authorization",
                )
            elif step == "stop":
                await service.stop(admin, owner)
            elif step == "start":
                check(service.stopped and not service.resumed, "Restart order")
                await service.start(restart=True)
            else:
                check(case in ACTIONS and box.jobs == 1, "Mailbox order")
                await box.advance(step)
                if case == "manual" and step == "completed":
                    cache = snapshot(box.cache)
                expected_job = snapshot(box.job)

        options = dict(
            url=service.url,
            password=password,
            name=case,
            stable=STABLE,
            newer=NEW_STABLE,
            label=box.label,
            offlineRecheck=offline_recheck,
        )
        summary = await browser(node, options, handle)
        unmodified()
        check(
            len(streams) >= 2 and streams[0] == 1 and streams[-1] == int(case not in {"revoked", "access"}),
            "Missing diagnostics",
        )
        summary["eventStreams"] = streams
        summary["jobs"] = box.jobs
        check(not actions and box.jobs == int(case in ACTIONS), "Queued job count")
        if not binary and case not in SWITCH:
            check(wake.call_count == box.jobs, "External wake count")
            summary["mockWakes"] = wake.call_count
        check((case in SWITCH) == (service.stopped and service.resumed), "Stop/restart coverage")
        if case in SWITCH:
            check(service.valid, "Observer announcement or 1012 close")
            summary["observer"] = service.observer
        check(
            ("GET", ENDPOINT) in rust_contract.checked
            and not rust_contract.issues
            and not rust_contract.placeholders,
            "H006 contract",
        )
        if case in ACTIONS:
            check(("POST", ENDPOINT) in rust_contract.checked, "H007 contract")
        return summary


async def browser(node, options, handle):
    from rust_diff import check

    proc = await asyncio.create_subprocess_exec(
        node,
        Path(__file__).with_name("rust_update_polling.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(85):
            proc.stdin.write(json.dumps(options).encode() + b"\n")
            await proc.stdin.drain()
            summary = None
            while line := await proc.stdout.readline():
                event = json.loads(line)
                if "summary" in event:
                    summary = event["summary"]
                    break
                await handle(event)
                proc.stdin.write(b"true\n")
                await proc.stdin.drain()
            check(await proc.wait() == 0 and summary is not None, "Browser regression")
            return summary
    finally:
        proc.stdin.close()
        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), 3)
            except TimeoutError:
                proc.kill()
                await proc.wait()


def run_cases(args):
    import rust_contract
    from rust_build_source import digest
    from rust_diff import CheckFailed, private_environment
    from rust_soak_container import scratch_parent
    from rust_soak_evidence import tree_digest

    if {name for _, name in socket.if_nameindex()} != {"lo"} or args.python_only == args.candidate_only:
        raise RuntimeError("Expected a single network-none worker")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Missing isolated Node")
    binary = args.binary.resolve(strict=True) if args.candidate_only else None
    dist = args.dist.resolve(strict=True)
    label = "Rust" if binary else "Python"

    def fingerprint():
        web = tree_digest(dist, [p for p in dist.rglob("*") if not p.is_dir() or p.is_symlink()])
        return "dist.sha256=" + web + (" binary.sha256=" + digest(binary) if binary else "")

    hashes = fingerprint()
    print(label, hashes, flush=True)
    failed = False
    for case in args.case or CASES:
        label_case = f"{case}/offline-recheck" if args.offline_recheck else case
        rust_contract.checked.clear()
        rust_contract.issues.clear()
        rust_contract.placeholders.clear()
        try:
            with tempfile.TemporaryDirectory(dir=scratch_parent()) as tmp, private_environment(Path(tmp)):
                os.environ.update(
                    TMP=os.environ["TMPDIR"],
                    TEMP=os.environ["TMPDIR"],
                    SQLITE_TMPDIR=os.environ["TMPDIR"],
                    CODEX_RC_UPDATE_CHECKS="0",
                )
                summary = asyncio.run(exercise(Path(tmp), binary, dist, node, case, args.offline_recheck))
            print(
                "PASS", label, label_case, CASES[case], json.dumps(summary, separators=(",", ":")), flush=True
            )
        except Exception as exc:
            failed = True
            reason = str(exc) if isinstance(exc, CheckFailed) else type(exc).__name__
            frame = extract_tb(exc.__traceback__)[-1]
            print("FAIL", label, label_case, reason, Path(frame.filename).name, frame.lineno, flush=True)
    if hashes != fingerprint():
        raise RuntimeError("Mounted inputs changed")
    return failed


def launch(args, mode):
    from rust_soak_container import ROOT, isolated, mount, node_modules, worker

    with isolated(args) as (root, cmd, inputs, image):
        disabled = root / "disabled"
        disabled.touch(mode=0o400)
        result = worker(
            cmd,
            [
                "--network",
                "none",
                *inputs,
                *mount(disabled, "/usr/bin/systemctl"),
                *mount(args.dist, "/dist"),
                *mount(ROOT / ".local/verify/browser", "/browser"),
                *mount(node_modules(), "/src/frontend/node_modules"),
                "-e",
                "PLAYWRIGHT_BROWSERS_PATH=/browser",
                image,
                "python",
                "-B",
                "scripts/test_rust_update_polling.py",
                "/candidate",
                "--dist",
                "frontend/dist",
                mode,
                *(["--offline-recheck"] if args.offline_recheck else []),
                *(flag for name in args.case or [] for flag in ("--case", name)),
            ],
            timeout=120 * len(args.case or CASES) + 40,
        )
        print(result.stdout.decode(), end="", flush=True)
        return result.returncode != 0


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument(
        "--offline-recheck",
        action="store_true",
        help="Separate service-stop control: fail H027 offline, then explicitly verify the login after restart",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--candidate-only", action="store_true")
    group.add_argument("--python-only", action="store_true")
    args = parser.parse_args()
    if args.offline_recheck:
        args.case = args.case or [name for name in CASES if name in SWITCH]
        if not set(args.case) <= SWITCH:
            parser.error("--offline-recheck requires a service-stop case")
    if Path("/.dockerenv").exists():
        return run_cases(args)
    modes = [] if args.candidate_only else ["--python-only"]
    if not args.python_only:
        modes.append("--candidate-only")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda mode: launch(args, mode), modes))
    return any(results)


if __name__ == "__main__":
    raise SystemExit(main())
