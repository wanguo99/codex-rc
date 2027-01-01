"""P5-05 through P5-08. Stock workbench with an echo-only SSH terminal."""

import asyncio
from contextlib import closing
import json
import os
import sqlite3
from functools import partial
from pathlib import Path
from uuid import uuid4

from codex_rc.server.appearance import DEFAULT_MENU_ORDER
from rust_diff import check
from rust_fixture import SAVED, SOCKET, success
from test_rust_scopes import appearance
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


class Replacement(Persistent):
    """Advance only on inventory probes, independently of foreground polling."""

    def __init__(self, root):
        super().__init__(root)
        self.instances[1] = "a" * 32
        self.snapshots = []

    def snapshot(self):
        with closing(sqlite3.connect(self.personal.as_uri() + "?mode=ro", uri=True)) as db:
            (row,) = db.execute("SELECT slot,instance,state,confirmed_at FROM thread_terminals").fetchall()
            return row

    async def control(self, p, script):
        if "list-sessions -F" in script and self.probes:
            # Capture the previous result before the next probe can overwrite it.
            self.snapshots.append(self.snapshot())
            if self.probes == 1:
                # Leave the attached scan unanswered until the SSH probe times out.
                self.probes += 1
                await p.wait_closed()
                return
            self.probe_failed = self.probes == 3  # First detached inspection.
            if self.probes == 2:
                self.instances[1] = "b" * 32
                self.active = True
        return await super().control(p, script)


async def mobile(root, binary, dist, port, *, case, engine):
    fixture = {"panes": Persistent, "inspect": Persistent, "replacement": Replacement}.get(case, Temporary)
    host = fixture(root)
    if case == "panes":
        host.instances = {1: "a" * 32, 3: "b" * 32}
    host.saved = {SAVED}
    host.prompt = b"\x1b[?2004hpaste-ready"
    async with service(host, root, binary, dist, port) as (owner, peer, body, cert, central, password):
        # A cold history item has no terminal button. Attach this synthetic
        # thread once, before the browser is allowed onto the workbench.
        path = f"targets/{body['targetId']}/threads/{SAVED}/resume"
        change = dict(connectionEpoch=body["epoch"], operationId=str(uuid4()))
        check(success(await owner.post(path, json=change))["state"] == "confirmed", "fixture ready")
        check(len(host.calls("thread/resume")) == 1, "one explicit attachment")
        requested = {k: body[k] for k in ("targetId", "threadId", "epoch")}
        saved = None
        if case == "paste":
            seed = appearance(success(await owner.get("appearance"))["revision"], "dark")
            seed["settings"].update(
                terminalPasteEnter=True,
                sessionMenuActions=["rename", "pin"],
                sessionMenuOrder=list(reversed(DEFAULT_MENU_ORDER)),
                planStageOrder="forward",
                chatSwipeLeft="menu",
                chatButtons=["terminal"],
            )
            saved = success(await owner.put("appearance", json=seed))
            check(
                saved["revision"] == seed["revision"] + 1
                and seed["settings"].items() <= saved["settings"].items(),
                "seed non-default menus and chat layout",
            )
        if case == "replacement":
            host.personal = central.with_name(central.name + ".personal.sqlite3")
        if case == "inspect":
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
                    scenario=case,
                    engine=engine,
                    scope=requested,
                    saved=saved,
                )
            )
            await asyncio.wait_for(proc.communicate(data.encode()), 90)
            check(proc.returncode == 0, f"{engine} terminal")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        check(
            not host.unexpected and len(host.calls("thread/resume")) == 1 and not host.calls("turn/start"),
            "no unexpected SSH or native operation",
        )
        if case == "replacement":
            before, failed, replaced, offline_failed = host.snapshots
            check(before[:3] == (1, "a" * 32, "idle") and before[3] > 0 and failed == before, "retain idle")
            check(
                replaced[:3] == (1, "b" * 32, "active")
                and replaced[3] > before[3]
                and offline_failed == replaced,
                "retain replacement and exact confirmation time",
            )
            current = host.snapshot()
            check(current[:3] == replaced[:3] and current[3] >= replaced[3], "read-only recheck")
            check(
                host.probes == 5
                and len(host.ptys) == 1
                and not host.created
                and not host.received
                and not host.kills,
                "no input, creation, end or reattachment",
            )
            return
        if case == "inspect":
            check(
                host.probes == 2 and not host.ptys and not host.received and not host.kills,
                "one explicit menu probe",
            )
            return
        if case == "panes":
            check(
                len(host.ptys) == 2
                and host.created == 1
                and host.kills == [(1, "a" * 32)]
                and set(host.instances) == {2, 3}
                and host.instances[3] == "b" * 32,
                "switch does not reattach or start a passive pane",
            )
            check(not host.received, "no remote input")
            return
        if case == "paste":
            check(
                success(await peer.get("appearance"))
                == dict(
                    revision=saved["revision"] + 5, settings=saved["settings"] | {"confirmSystemPaste": False}
                ),
                "five independent edits, stale skip cannot overwrite newer preferences",
            )
            check(
                len(host.ptys) == 3
                and b"".join(host.received)
                == (
                    b"\x1b[200~send\ronce\x1b[201~\x1b[200~enter\x1b[201~\r"
                    b"\x1b[200~direct\rpaste\x1b[201~\x1b[200~plain\x1b[201~"
                    b"\x1b[200~ask\ragain\x1b[201~\x1b[200~literal\x1b[201~"
                    b"\x1b[200~stale\ronce\x1b[201~"
                ),
                "only confirmed or direct pastes, one button Enter, no replay on reload",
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


if __name__ == "__main__":
    engine = os.environ.get("PLAYWRIGHT_BROWSER", "chromium")
    check(engine in ("chromium", "firefox"), "Unsupported terminal browser")
    print("Terminal browser", engine, flush=True)
    cases = ("mobile", "panes", "inspect", "paste", "replacement")
    main(__doc__, {case: partial(mobile, case=case, engine=engine) for case in cases})
