"""F24-006..012,018,019. Stock Chromium against disposable Python and Rust HTTPS services.

Run with BINARY --dist frontend/dist. Each backend runs in a separate network-none
container. Only the private updater mailbox is advanced by the fixture. No release
is fetched, installed or restarted.
"""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import tempfile
from time import time
from traceback import extract_tb
from unittest.mock import patch
from uuid import uuid4

# Expected mailbox jobs include the two observer checks only in 'replaced'.
CASES = {
    "policy": ("F24-006,F24-007,F24-011", 1),
    "conflict": ("F24-010", 0),
    "consent": ("F24-009", 0),
    "preview": ("F24-008,F24-011", 2),
    "loss": ("F24-012,F24-018,F24-019", 2),
    "replaced": ("F24-012,F24-019", 4),
    "rollback": ("F24-019", 1),
    "interrupted": ("F24-019", 1),
}
ENDPOINT = "/api/v2/admin/updates"
STABLE = "1.2.3"
NEW_STABLE = "1.2.4"
PREVIEW = "1.2.4-rc.1"


def release(channel):
    return dict(
        channel=channel,
        checkedAt=time(),
        latest=NEW_STABLE if channel == "stable" else PREVIEW,
        currentCommit="f" * 40,
        installable=True,
    )


class Mailbox:
    def __init__(self, admin, owner, state, binary):
        from test_rust_update_access import policy, write_private_json

        self.admin, self.owner = admin, owner
        self.label = "Rust" if binary else "Python"
        grant = policy(state, binary, [owner], managed=True, policyVersion=2)
        prefix = "update-" if binary else ""
        self.cache = grant.parent / (prefix + "cache.json")
        self.job = grant.parent / (prefix + "job.json")
        write_private_json(self.cache, release("stable") | {"latest": STABLE})
        self.jobs = 0
        self.peer_checks = 0
        self.ids = set()
        self.operation = None

    async def view(self):
        from rust_diff import check
        from rust_fixture import success
        from test_rust_update_access import UPDATES

        response = await self.admin.get(UPDATES)
        check(response.status_code == 200 and "x-rc-stub" not in response.headers, "H006 real status")
        status = success(response)
        check(status["managed"] and status["configurable"], "managed policy v2")
        return status

    async def reject(self, action, **kwargs):
        from rust_diff import check
        from test_rust_update_access import UPDATES

        before = await self.view()
        body = dict(operationId=str(uuid4()), action=action, **kwargs)
        response = await self.admin.post(UPDATES, json=body)
        check(
            response.status_code == 409 and "x-rc-stub" not in response.headers,
            ("H007 refusal", action, response.status_code),
        )
        check(await self.view() == before and not self.job.exists(), "rejected action changed state")

    async def posted(self, event):
        import httpx
        import rust_contract
        from codex_rc.server.updates import UpdateRequest
        from rust_diff import check

        # Preserve the original H007 body, even when Chromium never received the
        # response. The independent observer below goes over HTTPS again for H006.
        request = event["request"]
        UpdateRequest.model_validate_json(json.dumps(request), strict=True)
        op, action = request["operationId"], request["action"]
        check(op not in self.ids, "reused browser operation")
        self.ids.add(op)
        response = httpx.Response(
            event["status"],
            request=httpx.Request("POST", self.admin.base_url.join(ENDPOINT)),
            content=event["text"],
        )
        status = await self.view()
        if response.status_code == 409:
            check(action == "configure" and not self.job.exists(), "unexpected H007 conflict")
            check(status["revision"] != request["settings"]["revision"], "missing winner")
            return
        check(response.status_code == 202, ("H007", action, response.status_code))
        rust_contract.validate(response)
        check(not rust_contract.issues and response.json() == status, "H007 disagrees with H006 or model")
        if action == "configure":
            settings = request["settings"]
            check(status["revision"] == op and not self.job.exists(), "configuration queued a job")
            check(
                all(status[key] == settings[key] for key in ("channel", "period", "strategy")),
                "settings readback",
            )
            if settings["channel"] == "preview":
                check(status["latest"] is None and not status["installable"], "stale stable candidate")
                await self.reject("install", target=STABLE)
            return
        self.jobs += 1
        self.operation = op
        row = self.row()
        check(row["action"] == action and row["target"] == request["target"], "wrong queued command")
        check(row["state"] == status["state"] == "queued" and status["operationId"] == op, "queued H006")
        check(status["installPhase"] == ("queued" if action == "install" else None), "queued phase")

    def row(self):
        from rust_diff import check

        check(not self.job.is_symlink() and self.job.stat().st_mode & 0o777 == 0o600, "job privacy")
        row = json.loads(self.job.read_bytes())
        check(
            row["identity"]["user_id"] == self.owner and row["id"] == self.operation, "job actor or receipt"
        )
        return row

    async def advance(self, step):
        from rust_diff import check
        from test_rust_update_access import write_private_json

        row = self.row()
        state, phase = step, None
        counts = [None, None]
        if row["action"] == "check":
            check((row["state"], step) in {("queued", "checking"), ("checking", "completed")}, "check order")
            if step == "completed":
                write_private_json(self.cache, release((await self.view())["channel"]))
        else:
            previous = "restarting" if row.get("restarting") else row["state"]
            allowed = {
                "queued": {"unknown", "downloading"},
                "downloading": {"downloading", "verifying", "interrupted"},
                "verifying": {"installing"},
                "switching": {"restarting"},
                "restarting": {"rolledBack", "completed"},
            }
            check(step in allowed.get(previous, ()), ("install order", previous, step))
            phase = step if step in {"downloading", "verifying", "installing", "restarting"} else None
            if step in {"unknown", "downloading"}:
                state = phase = "downloading"
                counts = [519999, None if step == "unknown" else 2000000]
            elif step in {"installing", "restarting"}:
                state = "switching"
        row.update(
            state=state,
            downloadedBytes=counts[0],
            totalBytes=counts[1],
            restarting=step == "restarting",
            error="synthetic recovery" if state in {"rolledBack", "interrupted"} else None,
        )
        write_private_json(self.job, row)
        status = await self.view()
        check(status["operationId"] == self.operation and status["state"] == state, ("H006 receipt", step))
        check(status["installPhase"] == phase, ("H006 installPhase", step))
        check([status["downloadedBytes"], status["totalBytes"]] == counts, ("H006 bytes", step))

    async def replace_with_peer_check(self):
        """Finish this slot, then let the observer device win a new real H007."""
        from rust_diff import check
        from rust_fixture import success
        from test_rust_update_access import UPDATES

        if self.row()["action"] == "install":
            await self.advance("downloading")
            await self.advance("interrupted")
        else:
            await self.advance("checking")
            await self.advance("completed")
        op = str(uuid4())
        response = await self.admin.post(UPDATES, json=dict(action="check", operationId=op))
        check(response.status_code == 202 and "x-rc-stub" not in response.headers, "peer H007")
        view = success(response)
        check(view["state"] == "queued" and view["operationId"] == op and op not in self.ids, "peer check")
        self.operation = op
        self.peer_checks += 1
        self.jobs += 1
        await self.advance("checking")
        await self.advance("completed")


async def browser(node, url, password, name, box):
    from rust_diff import check

    proc = await asyncio.create_subprocess_exec(
        node,
        Path(__file__).with_name("rust_update_flows.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )

    async def send(data):
        proc.stdin.write(json.dumps(data).encode() + b"\n")
        await proc.stdin.drain()

    try:
        async with asyncio.timeout(75):
            await send(
                dict(
                    url=url,
                    password=password,
                    name=name,
                    stable=STABLE,
                    newer=NEW_STABLE,
                    preview=PREVIEW,
                    label=box.label,
                )
            )
            while line := await proc.stdout.readline():
                event = json.loads(line)
                if "request" in event:
                    await box.posted(event)
                    if name == "replaced":
                        await box.replace_with_peer_check()
                else:
                    await box.advance(event["step"])
                await send(True)
            check(await proc.wait() == 0, "Chromium scenario")
    finally:
        if proc.returncode is None:
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except TimeoutError:
                proc.kill()
                await proc.wait()


async def exercise(root, binary, dist, node, name):
    import rust_contract
    from codex_rc.server import updates
    from rust_cli import free_port
    from rust_diff import check, start_rust
    from rust_fixture import login
    from test_rust_accounts import rotate
    from test_rust_windows_fixture import service

    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        if binary:
            (root / "known_hosts").touch(mode=0o600)
            initial, cert, db = stack.enter_context(start_rust(root, port, binary))
        else:
            # The in-process HTTPS fixture serves /dist. No target is enrolled.
            check(Path("/dist").samefile(dist), "reference dist mount")
            (root / "windows").touch(mode=0o600)
            wake = stack.enter_context(patch.object(updates, "wake_updater", return_value=None))
            initial, cert, db = await stack.enter_async_context(service(root, port, False))
        check(db.resolve().is_relative_to(root) and db.is_file(), "private database")
        admin = await stack.enter_async_context(login(url, cert.parent, initial))
        password = secrets.token_urlsafe(24)
        owner = (await rotate(admin, initial, password))["user"]["id"]
        box = Mailbox(admin, owner, db.parent, binary)
        view = await box.view()
        check(view["latest"] == STABLE and view["state"] == "idle" and view["revision"] is None, "seed")
        if name == "consent":
            await box.reject(
                "configure",
                settings=dict(
                    period="weekly", strategy="auto", channel="stable", revision=None, confirmAutomatic=False
                ),
            )
        await browser(node, url, password, name, box)
        check(box.jobs == CASES[name][1], "job count")
        if not binary:
            check(wake.call_count == box.jobs, "wrong number of updater wakes")
        check(
            all((method, ENDPOINT) in rust_contract.checked for method in ("GET", "POST")),
            "H006/H007 missing",
        )
        check(not rust_contract.issues and not rust_contract.placeholders, "v2 contract")
        return len(box.ids), box.jobs, box.peer_checks


def run_cases(args):
    import rust_contract
    from rust_build_source import digest
    from rust_diff import CheckFailed, private_environment
    from rust_soak_container import scratch_parent
    from rust_soak_evidence import tree_digest

    if {name for _, name in socket.if_nameindex()} != {"lo"} or args.python_only == args.candidate_only:
        raise RuntimeError("Run one backend in a network-none container")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Missing Node")
    binary = args.binary.resolve(strict=True) if args.candidate_only else None
    label = "Rust" if binary else "Python"

    def fingerprints():
        dist = args.dist.resolve(strict=True)
        web = tree_digest(dist, [p for p in dist.rglob("*") if not p.is_dir() or p.is_symlink()])
        return f"dist.sha256={web}" + (f" binary.sha256={digest(binary)}" if binary else "")

    # A concurrent build can replace the host's filename. Identify the bytes
    # mounted inside this particular worker for the entire browser run.
    inputs = fingerprints()
    print(label, inputs, flush=True)
    failures = 0
    for name in args.case or CASES:
        rust_contract.checked.clear()
        rust_contract.issues.clear()
        rust_contract.placeholders.clear()
        try:
            with tempfile.TemporaryDirectory(dir=scratch_parent()) as tmp, private_environment(Path(tmp)):
                os.environ.update(TMP=os.environ["TMPDIR"], TEMP=os.environ["TMPDIR"])
                posts, jobs, peers = asyncio.run(exercise(Path(tmp), binary, args.dist, node, name))
            print(
                "PASS",
                label,
                name,
                CASES[name][0],
                f"H006/H007 browserPosts={posts} jobs={jobs} peerChecks={peers}",
                flush=True,
            )
        except Exception as exc:
            failures += 1
            # Never dump page content, service output or authentication data.
            reason = str(exc) if isinstance(exc, CheckFailed) else type(exc).__name__
            frame = extract_tb(exc.__traceback__)[-1]
            print(
                "FAIL",
                label,
                name,
                CASES[name][0],
                reason,
                Path(frame.filename).name,
                frame.lineno,
                flush=True,
            )
    if inputs != fingerprints():
        raise RuntimeError("Mounted inputs changed during browser regression")
    return bool(failures)


def launch(args, mode):
    from rust_soak_container import ROOT, isolated, mount, node_modules, worker

    with isolated(args) as (root, cmd, inputs, image):
        # No system bus is mounted. Hide even the image's systemctl executable.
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
                "scripts/test_rust_update_flows.py",
                "/candidate",
                "--dist",
                "frontend/dist",
                mode,
                *(flag for name in args.case or [] for flag in ("--case", name)),
            ],
            timeout=120 * len(args.case or CASES) + 35,
        )
        print(result.stdout.decode(), end="", flush=True)
        return result.returncode != 0


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--case", action="append", choices=CASES)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--candidate-only", action="store_true")
    group.add_argument("--python-only", action="store_true")
    args = parser.parse_args()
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
