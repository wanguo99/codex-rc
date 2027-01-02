"""F09-003. Empty allowlist on both binaries and constructor-only scopes on Python.

There is no public allowlist configuration in either backend. Exercise restricted
Rust scopes in unit tests or an explicitly specified constructor fixture. The
production binary does not accept the fixture input.
"""

import argparse
import asyncio
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from rust_cli import free_port
from rust_contract import checked, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, Fixture, login, success
from test_rust_accounts import rotate

OTHER_LIVE, OTHER_SAVED = str(uuid4()), str(uuid4())
VISIBLE = {ACTIVE, SAVED}
ALL = VISIBLE | {OTHER_LIVE, OTHER_SAVED}


@contextmanager
def reference(root, port, dist, allowed):
    if not allowed:
        with start_python(root, port, dist) as server:
            yield server
        return

    # Inject the constructor argument only in this fixture's child interpreter.
    # Use the unchanged reference launcher for its private vault, TLS and SSH pins.
    def scoped(cmd, **options):
        check(cmd[-2:] == ["-c", "from rust_diff_python import _serve; _serve()"], "reference launcher")
        code = (
            "from functools import partial; from codex_rc.server import runtime; "
            f"runtime.SessionManager=partial(runtime.SessionManager,allowlist=frozenset({sorted(allowed)!r})); "
        )
        return subprocess.Popen([*cmd[:-1], code + cmd[-1]], **options)

    with ExitStack() as stack:
        launcher = SimpleNamespace(Popen=scoped, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL)
        with patch("rust_diff_python.subprocess", launcher):
            server = stack.enter_context(start_python(root, port, dist))
        yield server


class Scope(Fixture):
    def meta(self, thread):
        return dict(super().meta(thread), cwd="/workspace" if thread in VISIBLE else "/excluded")

    def __init__(self, root):
        super().__init__(root)
        self.loaded = {ACTIVE, OTHER_LIVE}
        self.saved = ALL.copy()
        self.pending = None

    async def rpc(self, ws, method, params):
        if method == "initialize" and params["capabilities"] == {"experimentalApi": True}:
            return {"userAgent": "synthetic/1"}
        if method == "thread/list" and params.get("sortKey") == "recency_at":
            # A wider history response must still pass local eligibility checks.
            check(params["currentAccountOnly"] and not params["archived"], "history scope")
            return {"data": [self.meta(i) for i in sorted(self.saved)]}
        return await super().rpc(ws, method, params)

    def attached(self):
        return sorted(p["threadId"] for p in self.calls("thread/resume"))


async def resume(client, path, epoch):
    return await client.post(path + "/resume", json={"connectionEpoch": epoch, "operationId": str(uuid4())})


async def denied(client, host, history, epoch):
    for ident in (OTHER_LIVE, OTHER_SAVED):
        before = len(host.frames)
        page = success(await client.get(history, params={"search": ident}))
        check(not page["threads"] and not page["nextCursor"], "exact search disclosed excluded ID")
        path = f"{history}/{ident}"
        response = await client.get(path + "/transcript")
        check(response.status_code == 404, ("excluded transcript", response.status_code))
        response = await resume(client, path, epoch)
        check(
            response.status_code == 200 and response.json().get("state") == "rejected",
            (
                "excluded resume",
                response.status_code,
                response.json().get("code"),
                response.json().get("state"),
            ),
        )
        check(
            not any(frame.get("method", "").startswith("thread/") for frame in host.frames[before:]),
            "excluded ID reached native history or attachment",
        )


async def run(root, binary, dist, allowed):
    if binary and allowed:
        os.environ["TEST_THREAD_SCOPE"] = ",".join(sorted(allowed))
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Scope(root).listen() as host:
        server = start_rust(root, port, binary) if binary else reference(root, port, dist, allowed)
        with server as (password, cert, _):
            async with login(url, cert.parent, password) as owner:
                await rotate(owner, password, secrets.token_urlsafe(24))
                result = success(await owner.post(ENROLL, json=host.enrollment(False)))
                base = "targets/" + result["targetId"]
                history = base + "/threads"
                epoch = result["connectionEpoch"]
                visible = ALL & allowed if allowed else ALL
                loaded = visible & host.loaded
                initial_lists = len(host.calls("thread/list"))
                scan = success(await owner.post(base + "/scan"))
                check(scan["total"] == len(loaded) and not scan["unreadable"], "excluded roots counted")
                live = success(await owner.get(base + "/active-threads"))
                check(
                    set(live["loadedIds"]) == loaded and {row["id"] for row in live["threads"]} == loaded,
                    "active view",
                )
                check(host.attached() == sorted(loaded), "unexpected native subscriptions")
                if allowed:
                    prefs = success(await owner.get(base + "/preferences"))
                    check(prefs["writable"] is False, "restricted shared preference writes")
                    before = len(host.calls("thread/list"))
                    base_body = dict(connectionEpoch=epoch, revision=prefs["revision"], scope=prefs["scope"])
                    write = await owner.patch(
                        base + "/preferences", json=base_body | dict(data={"pins": [ACTIVE]})
                    )
                    item = base_body | dict(targetId=result["targetId"], positions={ACTIVE: 1, SAVED: 0})
                    order = await owner.patch("session-order", json=dict(pinned=False, targets=[item]))
                    check(
                        (write.status_code, order.status_code) == (409, 409),
                        "restricted preference and order writes",
                    )
                    check(
                        success(await owner.get(base + "/preferences")) == prefs,
                        "restricted revision unchanged",
                    )
                    check(len(host.calls("thread/list")) == before, "blocked before directory")
                    groups = [
                        set(p["includedThreadIds"])
                        for p in host.calls("thread/list")[initial_lists:]
                        if "includedThreadIds" in p
                    ]
                    check(groups and all(group == loaded for group in groups), "unfiltered loaded membership")
                page = success(await owner.get(history))
                check(
                    {row["id"] for row in page["threads"]} == visible and set(page["loadedIds"]) == loaded,
                    "history view",
                )
                if allowed:
                    request = [p for p in host.calls("thread/list") if p.get("sortKey") == "recency_at"][-1]
                    expected = sorted(allowed) if len(allowed) <= 100 else None
                    check(request.get("includedThreadIds") == expected, "history filter threshold")
                    check(all(p["threadId"] in loaded for p in host.calls("thread/read")), "excluded read")
                    await denied(owner, host, history, epoch)
                    common = success(await owner.get(base + "/directories"))
                    check(common["paths"] == ["/workspace"], "excluded directory returned")
                    scope = {"connectionEpoch": epoch}
                    denied_tree = await owner.post(base + "/directory-tree", json=scope)
                    check(denied_tree.status_code == 409, "restricted SFTP tree")
                    denied_create = await owner.post(
                        base + "/directories", json=dict(scope, parent="invalid", name="child")
                    )
                    check(denied_create.status_code == 409, "restricted mkdir")
                    check(not (host.file_root / "child").exists(), "directory created")
                check(host.attached() == sorted(loaded), "implicit history resume")
                receipt = success(await resume(owner, f"{history}/{SAVED}", epoch))
                check(
                    receipt["state"] == "confirmed" and host.attached() == sorted(loaded | {SAVED}),
                    "allowed restore",
                )
                check(
                    len(host.auth) == 1
                    and not host.responses
                    and not host.unexpected
                    and not host.calls("turn/start"),
                    "unexpected side effect",
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--scoped-fixture", type=Path, help="Separate test-only constructor build")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--python-only", action="store_true")
    modes.add_argument("--candidate-only", action="store_true")
    args = parser.parse_args()
    if not args.python_only and not args.binary:
        parser.error("Rust binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    profiles = [(binary, [0] if binary else [0, 100, 101]) for binary in binaries]
    if args.scoped_fixture:
        fixture = args.scoped_fixture.resolve(strict=True)
        if args.python_only or fixture.samefile(args.binary):
            parser.error("Separate constructor build required")
        profiles.append((fixture, [100, 101]))
    for binary, sizes in profiles:
        checked.clear()
        print(
            "Rust constructor fixture" if sizes == [100, 101] else ("Rust" if binary else "Python"),
            flush=True,
        )
        for size in sizes:
            allowed = VISIBLE | {str(uuid4()) for _ in range(size - 2)} if size else set()
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), allowed))
            print("PASS allowlist length", size, flush=True)
        finish()
        print("operations", sorted(checked), flush=True)
