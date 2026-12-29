"""P5-04. Literal path, split marker, full binary frames and tmux fallback."""

import asyncio
from base64 import b64encode
import json
import re
import secrets
import shlex
from uuid import uuid4

from rust_diff import check
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_terminal import Terminal, terminal
from test_rust_terminal_observations import enabled
from test_rust_workspace_frames import main

DATA = bytes(range(256)) * 256


class Transport(Terminal):
    def __init__(self, root):
        super().__init__(root)
        self.cwd = "/synthetic/空 格 ' ; $(false) $HOME"
        self.received = []
        self.mode = "missing"

    async def command(self, p):
        if not p.get_terminal_type():
            if "list-sessions -F" not in (p.command or ""):
                return await super().command(p)
            if self.mode == "missing":
                p.stdout.write(b"unsupported\n")
            p.exit(int(self.mode == "failure"))
            return
        self.ptys.append(p.get_terminal_size()[:2])
        args = shlex.split(p.command or "")
        check(args[:3] == ["exec", "/bin/sh", "-c"] and len(args) == 4, "fixed startup")
        script = args[3]
        check(self.cwd not in script and b64encode(self.cwd.encode()).decode() in script, "literal cwd")
        marker = re.search(r"rc[0-9a-f]{32}", script)[0].encode()
        check("tmux" not in script, "no managed shell")
        if self.mode == "malformed":
            p.stdout.write(marker + b":missing:!!!\n")
            p.exit(0)
            return
        p.stdout.write(b"discarded banner\n" + marker[:7])
        await asyncio.sleep(0.03)
        p.stdout.write(marker[7:] + b"\r\nprompt")
        try:
            while data := await p.stdin.read(65536):
                self.received.append(data)
                p.stdout.write(data)
        finally:
            p.close()


async def transport(root, binary, dist, port):
    host = Transport(root)
    async with host.serve():
        with enabled(root, binary, dist, port) as (initial, cert, _):
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                link = success(await owner.post(ENROLL, json=host.enrollment(True)))
                body = dict(
                    type="open",
                    targetId=link["targetId"],
                    epoch=link["connectionEpoch"],
                    threadId=SAVED,
                    cols=90,
                    rows=30,
                    slot=2,
                )

                async def open_pty(ws, **extra):
                    await ws.send(json.dumps(body | dict(pageId=str(uuid4())) | extra))
                    return json.loads(await asyncio.wait_for(ws.recv(), 8))

                for host.mode, code in (("missing", "unsupported"), ("failure", "probe"), ("empty", "slot")):
                    async with terminal(owner, cert) as ws:
                        answer = await open_pty(ws, instance="a" * 32)
                        check(
                            answer == dict(type="error", code=code), ("no silent replacement", code, answer)
                        )
                check(not host.ptys, "opened unexpected shell")
                host.mode = "malformed"
                async with terminal(owner, cert) as ws:
                    check(
                        await open_pty(ws, slot=None) == dict(type="error", code="directory"),
                        "malformed marker",
                    )
                host.mode = "missing"
                for thread, invalid in ((SAVED, b""), (ACTIVE, DATA + b"!")):
                    async with terminal(owner, cert) as ws:
                        ready = await open_pty(ws, threadId=thread)
                        check(
                            ready
                            == dict(
                                type="ready",
                                user=host.login,
                                host="127.0.0.1",
                                port=host.port,
                                cwd=host.cwd,
                                windows=False,
                                persistent=False,
                            ),
                            "temporary fallback",
                        )
                        check(await asyncio.wait_for(ws.recv(), 3) == b"prompt", "prompt bytes retained")
                        await ws.send(DATA)
                        echoed = bytearray()
                        while len(echoed) < len(DATA):
                            chunk = await asyncio.wait_for(ws.recv(), 4)
                            check(isinstance(chunk, bytes) and 0 < len(chunk) <= 32768, "bounded output")
                            echoed.extend(chunk)
                        check(echoed == DATA, "lossless duplex")
                        await ws.send(invalid)
                        check(
                            json.loads(await asyncio.wait_for(ws.recv(), 4))
                            == dict(type="error", code="frame"),
                            "invalid frame",
                        )
                check(
                    b"".join(host.received) == DATA * 2 and host.ptys == [(90, 30)] * 3, "input exactly once"
                )
                check(not host.calls("thread/resume") and not host.calls("turn/start"), "no Codex writes")


if __name__ == "__main__":
    main(__doc__, dict(transport=transport))
