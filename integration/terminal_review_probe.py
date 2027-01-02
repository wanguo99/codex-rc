"""Private child for terminal_review.py. Only a read-only synthetic terminal inventory is available."""

import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback
from uuid import uuid4


def event(step, **data):
    print(json.dumps(dict(step=step, **data)), flush=True)


async def browser(owner, host, params):
    from rust_fixture import ACTIVE, SAVED, success
    from test_rust_connection_retire import stopped
    from test_rust_manual_stop import settled

    child = await asyncio.create_subprocess_exec(
        "node",
        "scripts/terminal_review_pair.mjs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    scope = params["scope"]
    base = "targets/" + scope["targetId"]
    current = scope["epoch"]
    changed = False
    response = None
    late_inventory = 0

    def attachments():
        return Counter(row["threadId"] for row in host.calls("thread/resume"))

    # Normal catalog discovery attaches each preloaded root once per connection.
    # A terminal check must never introduce an additional attachment.
    original = Counter({SAVED: 1, ACTIVE: 1})
    observed = {}

    async def send(data):
        child.stdin.write((json.dumps(data) + "\n").encode())
        await child.stdin.drain()

    try:
        await send(params)
        async with asyncio.timeout(78):
            while raw := await child.stdout.readline():
                row = json.loads(raw)
                if row.get("failure") == "browser":
                    assert type(row["nodeLine"]) is int
                    print(json.dumps(dict(failure="browser", nodeLine=row["nodeLine"])), flush=True)
                    await child.wait()
                    return False
                step = row["step"]
                observed[step] = attachments()
                if step == "hold":
                    assert params["condition"] == "switch"
                    await asyncio.wait_for(host.held.wait(), 6)
                    event("pending")
                    await send(True)
                elif step == "release":
                    assert host.held.is_set() and not host.resume.is_set()
                    host.resume.set()
                    await send(True)
                elif step == "disconnect":
                    assert params["condition"] == "epoch" and not changed and host.probes == 1
                    await stopped(owner, base, current)
                    event("offline")
                    await send(True)
                elif step == "reconnect":
                    success(await owner.post(base + "/reconnect", json={"operationId": str(uuid4())}))
                    next_state = await settled(owner, base, "online")
                    assert next_state["connectionEpoch"] and next_state["connectionEpoch"] != current
                    changed = True
                    event("online")
                    await send(next_state["connectionEpoch"])
                elif step == "done":
                    assert response is None
                    response = row
                else:
                    allowed = {
                        "visible",
                        "loading",
                        "other",
                        "discard",
                        "reselected",
                        "inventory",
                        "cancel",
                        "settled",
                        "cleared",
                    }
                    assert step in allowed
                    if step == "settled":
                        assert row["lateMessages"] == 0
                        late_inventory = row["lateInventoryFrames"]
                        assert type(late_inventory) is int and late_inventory in (0, 1)
                    print(json.dumps(row), flush=True)
            assert await child.wait() == 0 and response is not None
        assert changed == (params["condition"] == "epoch")
        expected = 1 if changed else 2
        assert (
            host.probes == 2
            and changed
            or (not changed and host.held.is_set() and host.resume.is_set() and host.probes in (2, 3))
        )
        assert (
            not host.unexpected
            and not host.ptys
            and not host.created
            and not host.received
            and not host.kills
        )
        assert not host.calls("turn/start")
        assert not host.responses
        assert observed["visible"] == original
        assert observed["loading"] == original
        expected_attachments = original + original if changed else original
        assert observed["reselected"] == expected_attachments
        assert observed["inventory"] == expected_attachments
        assert attachments() == expected_attachments
        if not changed:
            assert observed["hold"] == observed["cancel"] == observed["settled"] == original
        assert host.instances == {2: "b" * 32} and host.auth and host.paths
        assert response["inspections"] == expected and response["terminalSockets"] == expected
        return dict(
            inspections=response["inspections"],
            terminalSockets=response["terminalSockets"],
            opens=response["opens"],
            inputBytes=response["inputBytes"],
            ptys=len(host.ptys),
            resumes=sum((attachments() - expected_attachments).values()),
            terminalPaneLoads=response["terminalPaneLoads"],
            changedEpoch=changed,
            late_inventory=late_inventory,
        )
    finally:
        host.resume.set()
        if child.returncode is None:
            child.kill()
        await child.wait()


async def exercise(root, group, engine, view, condition):
    from rust_cli import free_port
    from rust_fixture import ACTIVE, SAVED
    from test_rust_terminal import terminal
    from test_rust_terminal_browser import Persistent
    from test_rust_terminal_input import service, start

    class ReadOnly(Persistent):
        """Model only stock inventory reads. No command is interpreted, no PTY exists."""

        async def command(self, p):
            if p.get_terminal_type():
                self.unexpected.append("pty")
                p.exit(1)
                return
            await super().command(p)

        async def control(self, p, script):
            if "list-sessions -F" not in script and "list-panes -s" not in script:
                self.unexpected.append("non-inventory")
                p.exit(1)
                return
            if "list-sessions -F" in script and self.probes == 2:
                self.held.set()
                await asyncio.wait_for(self.resume.wait(), 12)
                if p.is_closing():
                    return
            await super().control(p, script)

    host = ReadOnly(root)
    host.held, host.resume = asyncio.Event(), asyncio.Event()
    host.loaded = {SAVED, ACTIVE}
    host.saved = host.loaded.copy()
    host.active = True
    host.instances = {2: "a" * 32}
    binary = Path("/service") if group == "D" else None
    port = free_port()
    assert port > 1024 and port not in (7002, 8001)
    async with service(host, root, binary, Path("/app/frontend/dist"), port) as (
        owner,
        _,
        body,
        cert,
        _,
        password,
    ):
        scope = {k: body[k] for k in ("targetId", "epoch", "threadId")}
        assert scope["threadId"] == SAVED
        async with terminal(owner, cert) as socket:
            before = await start(socket, scope, type="inspect")
            assert before["type"] == "inventory" and host.probes == 1
            (old,) = before["slots"]
            assert old["state"] == "active" and old["slot"] == 2 and old["instance"] == host.instances[2]
        host.instances = {2: "b" * 32}
        host.active = False
        event("seed")
        return await browser(
            owner,
            host,
            dict(
                url=f"https://127.0.0.1:{port}",
                password=password,
                scope=scope,
                engine=engine,
                view=view,
                condition=condition,
            ),
        )


def run():
    assert Path(__file__).resolve() == Path("/app/scripts/terminal_review_probe.py")
    assert os.geteuid() and os.environ["HOME"] == os.environ["TMPDIR"] == "/r"
    assert os.environ["PLAYWRIGHT_BROWSERS_PATH"] == "/browsers"
    assert {line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]} == {
        "lo"
    }
    from rust_diff import private_environment

    group, engine, view, condition = sys.argv[1:]
    assert group in ("B", "D") and engine in ("chromium", "firefox", "webkit")
    assert view in ("desktop", "touch") and condition in ("switch", "epoch")
    with TemporaryDirectory(dir="/r") as name, private_environment(Path(name)):
        root = Path(name)
        (root / "known_hosts").touch(mode=0o600)
        result = asyncio.run(exercise(root, group, engine, view, condition))
    if not result:
        return 1
    late_inventory = result.pop("late_inventory")
    event("verified", **result)
    return int(late_inventory > 0)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit(2)
    try:
        sys.exit(run())
    except Exception as exc:
        own = [
            frame.lineno for frame in traceback.extract_tb(exc.__traceback__) if frame.filename == __file__
        ]
        print(
            json.dumps(
                dict(
                    failure="timeout" if isinstance(exc, TimeoutError) else "driver",
                    pythonLine=own[-1] if own else 0,
                )
            )
        )
        sys.exit(1)
