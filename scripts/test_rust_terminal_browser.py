"""P5-05/06/07. Mobile terminal on the stock workbench against an echo-only PTY."""

import asyncio
import json
import os
from functools import partial
from pathlib import Path
from uuid import uuid4

from rust_diff import check
from rust_fixture import SAVED, SOCKET, success
from test_rust_terminal import terminal
from test_rust_terminal_input import Pane, service, start
from test_rust_terminal_slots import Multi
from test_rust_workspace_frames import main


class History:
    async def rpc(self, ws, method, params):
        if method == "account/rateLimits/read":
            return {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 20}}}}
        if method in ("thread/turns/list", "thread/items/list"):
            return {"data": []}
        return await super().rpc(ws, method, params)


class Temporary(History, Pane):
    async def control(self, p, script):
        check("list-sessions -F" in script, "no other tmux operations")
        p.stdout.write(b"unsupported\n")
        p.exit(0)


class Persistent(History, Multi):
    pass


async def mobile(root, binary, dist, port, *, persistent=False, inspect=False):
    host = Persistent(root) if persistent or inspect else Temporary(root)
    if persistent:
        host.instances = {1: "a" * 32, 3: "b" * 32}
    host.saved = {SAVED}
    host.prompt = b"\x1b[?2004hpaste-ready"
    async with service(host, root, binary, dist, port) as (owner, _, body, cert, _, password):
        # A cold history item has no terminal button. Attach this synthetic
        # thread once, before the browser is allowed onto the workbench.
        path = f"targets/{body['targetId']}/threads/{SAVED}/resume"
        change = dict(connectionEpoch=body["epoch"], operationId=str(uuid4()))
        check(success(await owner.post(path, json=change))["state"] == "confirmed", "fixture ready")
        check(len(host.calls("thread/resume")) == 1, "one explicit attachment")
        requested = None
        if inspect:
            requested = {k: body[k] for k in ("targetId", "threadId", "epoch")}
            host.instances[2] = "b" * 32
            host.active = True
            async with terminal(owner, cert) as ws:
                old = await start(ws, requested, type="inspect")
                check(old["slots"][0]["state"] == "active" and host.probes == 1, "seed observation")
            host.active = False
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("rust_terminal_browser.mjs")),
            stdin=asyncio.subprocess.PIPE,
            env=dict(os.environ, NODE_PATH=str(dist.parent / "node_modules")),
        )
        try:
            data = json.dumps(
                dict(
                    url=f"https://127.0.0.1:{port}",
                    password=password,
                    persistent=persistent,
                    inspect=requested,
                )
            )
            await asyncio.wait_for(proc.communicate(data.encode()), 90)
            check(proc.returncode == 0, "Chromium terminal")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if inspect:
            check(
                host.probes == 2
                and not host.ptys
                and not host.received
                and not host.kills
                and not host.unexpected,
                "one explicit menu probe",
            )
            check(len(host.calls("thread/resume")) == 1 and not host.calls("turn/start"), "no commands")
            return
        if persistent:
            check(
                len(host.ptys) == 2
                and host.created == 1
                and host.kills == [(1, "a" * 32)]
                and set(host.instances) == {2, 3}
                and host.instances[3] == "b" * 32,
                "switch does not reattach or start a passive pane",
            )
            check(
                not host.unexpected
                and not host.received
                and len(host.calls("thread/resume")) == 1
                and not host.calls("turn/start"),
                "no remote input",
            )
            return
        expected = (
            "\x1b\t\x1b[A\x1b[B\rGit -/.\x7f\r\r1|\x03\x1ba"
            "\x03\x1b[H\x1b[F\x1b[A\x1b[D\x1b[B\x1b[Cx\x7f\x1b[3~ok\r\r\r拼"
        )
        for value, end in [("a\rb", ""), ("plain", "\r"), ("tail\r", "")]:
            expected += "\x1b[200~" + value + "\x1b[201~" + end
        expected += f"codex resume --remote unix://{SOCKET} {SAVED}\r"
        check(b"".join(host.received) == expected.encode() and len(host.ptys) == 1, "exact terminal input")
        check(
            not host.unexpected and len(host.calls("thread/resume")) == 1 and not host.calls("turn/start"),
            "echo only",
        )


if __name__ == "__main__":
    main(
        __doc__,
        dict(mobile=mobile, panes=partial(mobile, persistent=True), inspect=partial(mobile, inspect=True)),
    )
