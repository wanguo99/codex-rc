"""P5-04. Order overlapping, independent SSH inventory scans by observation time."""

import asyncio
from contextlib import closing
import json
import secrets
import shlex
import sqlite3
from uuid import uuid4

from rust_diff import check, start_python, start_rust
from rust_fixture import ENROLL, PIN_SETTING, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_terminal import Terminal, terminal
from test_rust_workspace_frames import main


class Inventory(Terminal):
    def __init__(self, root):
        super().__init__(root)
        self.instance = "a" * 32
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()
        self.failed = False

    async def command(self, process):
        if not process.get_terminal_type() and (process.command or "").startswith("exec /bin/sh -c "):
            script = shlex.split(process.command)[-1]
            if "list-sessions -F" in script:
                if self.instance:
                    process.stdout.write(f"1:rc1-{self.instance}\n".encode())
            elif "list-panes -s -t =rc1-" in script:
                if "rc1-" + "a" * 32 in script:
                    self.waiting.set()
                    await self.release.wait()
                    process.stdout.write(b"0:9:bash\n")
                elif self.failed:
                    process.exit(1)
                    return
                else:
                    process.stdout.write(b"0:8:fixture-job\n")
            else:
                raise AssertionError("unexpected tmux operation")
            process.exit(0)
            return
        await super().command(process)


def enabled(root, binary, dist, port):
    if not binary:
        return start_python(root, port, dist, ssh_terminal_enabled=True)
    config = root / "test.toml"
    config.write_text(
        f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\n"
        "ssh_direct_only=true\nssh_terminal_enabled=true\n"
    )
    config.chmod(0o600)
    return start_rust(root, port, binary)


async def overlapping(root, binary, dist, port):
    host = Inventory(root)
    url = f"https://127.0.0.1:{port}"
    async with host.serve():
        with enabled(root, binary, dist, port) as (initial, cert, central):
            async with login(url, cert.parent, initial) as owner:
                password = secrets.token_urlsafe(24)
                await rotate(owner, initial, password)
                link = success(await owner.post(ENROLL, json=host.enrollment(True)))
                target = link["targetId"]
                data = dict(type="inspect", targetId=target, epoch=link["connectionEpoch"], threadId=SAVED)

                async def inspect(client):
                    async with terminal(client, cert) as ws:
                        await ws.send(json.dumps(data | dict(pageId=str(uuid4()))))
                        response = json.loads(await asyncio.wait_for(ws.recv(), 10))
                        check(response["type"] == "inventory", ("inventory", response.get("code")))
                        (row,) = response["slots"]
                        return row

                async with login(url, cert.parent, password) as peer:
                    early = asyncio.create_task(inspect(owner))
                    try:
                        await asyncio.wait_for(host.waiting.wait(), 6)
                        host.instance = "b" * 32
                        replacement = await inspect(peer)
                        check(
                            replacement["state"] == "active" and replacement["instance"] == host.instance,
                            "replacement",
                        )
                    finally:
                        host.release.set()
                    check(await early == replacement, "late result must return newer metadata")
                    host.failed = True
                    current = await inspect(owner)
                    check(current == replacement | dict(state="unknown"), "failed probe keeps time")
                    host.instance = None
                    ended = await inspect(peer)
                    check(
                        ended["state"] == "ended"
                        and ended["instance"] == replacement["instance"]
                        and ended["confirmedAt"] >= replacement["confirmedAt"],
                        "confirmed disappearance",
                    )
                    check(await inspect(owner) == ended, "ended timestamp stable")
                check(not host.ptys and not host.calls("thread/resume"), "inspection is read only")
        personal = central.with_name(central.name + ".personal.sqlite3")
        with closing(sqlite3.connect(personal.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT target,thread,slot,instance,state,confirmed_at FROM thread_terminals")
            check(
                rows.fetchall() == [(target, SAVED, 1, "b" * 32, "ended", ended["confirmedAt"])],
                "only the new observation persists",
            )


if __name__ == "__main__":
    main(__doc__, dict(overlapping=overlapping))
