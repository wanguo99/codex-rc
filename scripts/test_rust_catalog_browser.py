"""F09-069/078/082, F14-033. Original Chromium workbench on two isolated SSH targets."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile

import httpx

from rust_cli import free_port
from rust_contract import finish, validate
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_control import ControlFixture


class CatalogHost(ControlFixture):
    def __init__(self, root, name, foreground):
        super().__init__(root / name)
        self.account = name
        self.foreground = foreground
        # The original recent order breaks ties by label then by native ID.
        # Keep the two rows sharing an ID adjacent, regardless of random UUIDs.
        self.saved = {max(ACTIVE, SAVED)}
        if name == "alpha":
            self.saved = {ACTIVE, SAVED}
            if foreground:
                self.saved = {ACTIVE}
                self.loaded.add(ACTIVE)

    async def rpc(self, ws, method, params):
        # No unread assistant message. Opening the thread must not mark anything seen.
        if method == "account/rateLimits/read":
            return {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 20}}}}
        if method == "thread/items/list":
            return {"data": []}
        return await super().rpc(ws, method, params)

    def meta(self, thread):
        name = (
            "gamma"
            if self.account == "alpha" and not self.foreground and thread == max(ACTIVE, SAVED)
            else self.account
        )
        return super().meta(thread) | {
            "name": name,
            "updatedAt": {"alpha": 300, "beta": 200, "gamma": 100}[name],
        }


async def events(host, process):
    # Only the browser and this coroutine share the private temporary directory.
    hidden = Path(os.environ["TMPDIR"]) / "catalog-hidden"
    while not hidden.exists():
        if process.returncode is not None:
            return
        await asyncio.sleep(0.02)
    for status in ("active", "idle", "active", "idle"):
        await host.emit("thread/status/changed", status={"type": status, "activeFlags": []})
        await asyncio.sleep(0.2)
    hidden.with_name("catalog-ready").touch(exist_ok=False)


async def browser(dist, host, **params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_catalog_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        env=dict(os.environ, NODE_PATH=str(dist.parent / "node_modules")),
    )
    try:
        async with asyncio.timeout(80), asyncio.TaskGroup() as tasks:
            if host.foreground:
                tasks.create_task(events(host, proc))
            records, _ = await proc.communicate(json.dumps(params).encode())
            check(proc.returncode == 0, "Chromium catalog")
        # No auth headers or browser profiles cross the pipe. Validate the raw
        # replies delivered to Chromium, excluding the synthetic H114 path.
        for method, path, status, content in json.loads(records):
            request = httpx.Request(method, params["url"] + path)
            validate(httpx.Response(status, content=content, request=request))
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def run(root, binary, dist, case, *, legacy405=False):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(CatalogHost(root, name, case == "foreground").listen())
            for name in ("alpha", "beta")
        ]
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, path = stack.enter_context(service)
        db = stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)))
        actor = await stack.enter_async_context(login(url, cert.parent, initial))
        password = secrets.token_urlsafe(24)
        await rotate(actor, initial, password)
        targets = []
        for host in hosts:
            record = success(
                await actor.post(ENROLL, json=host.enrollment(False) | {"label": "host-" + host.account})
            )
            check(record["state"] == "online", "connection")
            targets.append(record["targetId"])

        async def views():
            return [success(await actor.get(f"targets/{target}/preferences")) for target in targets]

        prefs = await views()
        check(all(p["writable"] and p["scope"] and not p["revision"] for p in prefs), "initial scope")
        await browser(
            dist,
            hosts[0],
            case=case,
            legacy405=legacy405,
            url=url,
            password=password,
            active=ACTIVE if case == "foreground" else min(ACTIVE, SAVED),
            saved=max(ACTIVE, SAVED),
            prefs=prefs,
        )
        after = await views()
        if case == "foreground" or legacy405:
            check(prefs == after, "no persisted change")
        elif case == "sync":
            alpha, shared = sorted((ACTIVE, SAVED))
            check([p["revision"] for p in after] == [2, 2], "moves by two browsers")
            check([p["manualRanks"] for p in after] == [{alpha: 0, shared: 1}, {shared: 2}], "reverse order")
        else:
            alpha, shared = sorted((ACTIVE, SAVED))
            check([p["manualRanks"] for p in after] == [{alpha: 2, shared: 0}, {shared: 1}], "hidden slot")
            check([p["revision"] for p in after] == [2, 1], "one cross-target and one single-target write")
        check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "no journaled operations")
        for host in hosts:
            check(not host.responses and not host.unexpected, "no unexpected native effects")
            check(not any(host.calls(m) for m in ("turn/start", "turn/steer", "thread/start")), "no commands")
            resumes = host.calls("thread/resume")
            check(
                [c["threadId"] for c in resumes]
                == ([ACTIVE] if case == "foreground" and host.account == "alpha" else []),
                "only the initially loaded thread was attached, exactly once",
            )
    boundary = "(real H114 unavailable, expected 405)" if legacy405 and case != "foreground" else ""
    print("PASS", "Rust" if binary else "Python", "Chromium", case, boundary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--python-only", action="store_true")
    modes.add_argument("--candidate-only", action="store_true")
    cases = ("order", "foreground", "sync")
    parser.add_argument("--case", choices=cases, action="append")
    parser.add_argument("--legacy-405", action="store_true", help="verify a pre-H114 rollback binary")
    args = parser.parse_args()
    if args.legacy_405 and not args.candidate_only:
        parser.error("--legacy-405 requires --candidate-only")
    if not args.python_only and not args.binary:
        parser.error("binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    for binary in binaries:
        for case in args.case or cases:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(
                    run(Path(tmp), binary, args.dist.resolve(strict=True), case, legacy405=args.legacy_405)
                )
    finish()
