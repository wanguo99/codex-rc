"""P5-05. Mobile terminal on the stock workbench against an echo-only PTY."""

import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

from rust_diff import check
from rust_fixture import SAVED, SOCKET, success
from test_rust_terminal_input import Pane, service
from test_rust_workspace_frames import main


class Temporary(Pane):
    async def rpc(self, ws, method, params):
        if method in ("thread/turns/list", "thread/items/list"):
            return {"data": []}
        return await super().rpc(ws, method, params)

    async def control(self, p, script):
        check("list-sessions -F" in script, "no other tmux operations")
        p.stdout.write(b"unsupported\n")
        p.exit(0)


async def mobile(root, binary, dist, port):
    host = Temporary(root)
    host.saved = {SAVED}
    host.prompt = b"\x1b[?2004hpaste-ready"
    async with service(host, root, binary, dist, port) as (owner, _, body, _, _, password):
        # A cold history item has no terminal button. Attach this synthetic
        # thread once, before the browser is allowed onto the workbench.
        path = f"targets/{body['targetId']}/threads/{SAVED}/resume"
        change = dict(connectionEpoch=body["epoch"], operationId=str(uuid4()))
        check(success(await owner.post(path, json=change))["state"] == "confirmed", "fixture ready")
        check(len(host.calls("thread/resume")) == 1, "one explicit attachment")
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("rust_terminal_browser.mjs")),
            stdin=asyncio.subprocess.PIPE,
            env=dict(os.environ, NODE_PATH=str(dist.parent / "node_modules")),
        )
        try:
            data = json.dumps(dict(url=f"https://127.0.0.1:{port}", password=password))
            await asyncio.wait_for(proc.communicate(data.encode()), 90)
            check(proc.returncode == 0, "Chromium terminal")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        expected = "\x1b\t\x1b[A\x03\x1ba拼"
        for value, end in [("a\rb", ""), ("plain", "\r"), ("tail\r", "")]:
            expected += "\x1b[200~" + value + "\x1b[201~" + end
        expected += f"codex resume --remote unix://{SOCKET} {SAVED}\r"
        check(b"".join(host.received) == expected.encode() and len(host.ptys) == 1, "exact terminal input")
        check(len(host.calls("thread/resume")) == 1 and not host.calls("turn/start"), "echo only")


if __name__ == "__main__":
    main(__doc__, dict(mobile=mobile))
