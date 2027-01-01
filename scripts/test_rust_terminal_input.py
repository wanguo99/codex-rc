"""P5-05. Temporary and managed PTYs over synthetic SSH, no remote shell execution."""

import asyncio
from base64 import b64encode
from contextlib import asynccontextmanager, closing
from functools import partial
import json
import re
import secrets
import shlex
import sqlite3
from uuid import uuid4

import asyncssh
from rust_diff import check
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, success
from test_rust_accounts import rotate
from test_rust_saved import forget, metadata
from test_rust_terminal import Terminal, terminal
from test_rust_terminal_observations import enabled
from test_rust_workspace_frames import main


class Pane(Terminal):
    def __init__(self, root):
        super().__init__(root)
        self.pending = None
        self.sizes = []
        self.received = []
        self.instances = {}
        self.created = 0
        self.created_event = asyncio.Event()
        self.allow_create = asyncio.Event()
        self.allow_create.set()
        self.active = False
        self.directory_issue = None
        self.prompt = b""

    async def rpc(self, ws, method, params):
        if method == "account/read" and self.account == "apiKey":
            return dict(account=dict(type="apiKey"), requiresOpenaiAuth=False)
        return await super().rpc(ws, method, params)

    async def control(self, p, script):
        if "list-sessions -F" in script:
            for slot, instance in self.instances.items():
                p.stdout.write(f"{slot}:rc{slot}-{instance}\n".encode())
        elif "list-panes -s" in script:
            match = re.search(r"=rc([1-4])-([a-f0-9]{32}) ", script)
            if not match or self.instances.get(int(match[1])) != match[2]:
                p.exit(1)
                return
            p.stdout.write(b"0:12:fixture-tool\n" if self.active else b"0:12:bash\n")
        else:
            self.unexpected.append("control")
            p.exit(1)
            return
        p.exit(0)

    async def command(self, p):
        args = shlex.split(p.command or "")
        if not p.get_terminal_type():
            if args[:3] == ["exec", "/bin/sh", "-c"]:
                return await self.control(p, args[3])
            return await super().command(p)
        self.ptys.append(p)
        if args:
            check(args[:3] == ["exec", "/bin/sh", "-c"] and len(args) == 4, "literal shell")
            script = args[3]
            if "attach-session" in script:
                match = re.search(r"attach-session -t =rc([1-4])-([a-f0-9]{32})", script)
                slot, instance = int(match[1]), match[2]
                check(
                    re.search(r"tmux -L rc-[0-9a-f]{40}-" + str(slot) + r" -f /dev/null", script),
                    "slot server",
                )
                if "new-session" in script:
                    check(
                        slot not in self.instances and f"new-session -d -s rc{slot}-{instance} " in script,
                        "single creation",
                    )
                    self.created_event.set()
                    await self.allow_create.wait()
                    self.instances[slot] = instance
                    self.created += 1
                else:
                    check(self.instances.get(slot) == instance, "exact reattach")
            token = re.search(r"\brc[0-9a-f]{32}\b", script)[0].encode()
            if self.directory_issue:
                token += b":" + self.directory_issue + b":" + b64encode("/home/会话".encode())
            p.stdout.write(token + b"\r\n" + self.prompt)
        try:
            while True:
                try:
                    data = await p.stdin.read(4096)
                except asyncssh.TerminalSizeChanged:
                    self.sizes.append(p.get_terminal_size()[:2])
                    continue
                if not data:
                    break
                self.received.append(data)
                p.stdout.write(data)
        finally:
            p.close()


@asynccontextmanager
async def service(host, root, binary, dist, port):
    async with host.serve():
        with enabled(root, binary, dist, port) as (initial, cert, central):
            url = f"https://127.0.0.1:{port}"
            async with login(url, cert.parent, initial) as owner:
                password = secrets.token_urlsafe(24)
                await rotate(owner, initial, password)
                link = success(await owner.post(ENROLL, json=host.enrollment(True)))
                body = dict(
                    type="open",
                    targetId=link["targetId"],
                    epoch=link["connectionEpoch"],
                    threadId=SAVED,
                    cols=80,
                    rows=24,
                )
                async with login(url, cert.parent, password) as peer:
                    yield owner, peer, body, cert, central, password


async def frame(ws):
    return json.loads(await asyncio.wait_for(ws.recv(), 10))


async def start(ws, body, **extra):
    await ws.send(json.dumps(body | dict(pageId=str(uuid4())) | extra))
    return await frame(ws)


async def close(ws):
    await ws.send('{"type":"close"}')
    await asyncio.wait_for(ws.wait_closed(), 5)


async def input_frames(root, binary, dist, port):
    h = Pane(root)
    async with service(h, root, binary, dist, port) as (owner, peer, body, cert, central, _):
        for reason, label in [
            (b"missing", "会话工作目录不存在"),
            (b"denied", "没有权限进入会话工作目录"),
            (b"file", "会话路径不是目录"),
        ]:
            h.directory_issue = reason
            async with terminal(owner, cert) as ws:
                m = await start(ws, body)
                check(
                    m
                    == dict(
                        type="ready",
                        cwd="/home/会话",
                        directoryIssue=label,
                        user=h.login,
                        host="127.0.0.1",
                        port=h.port,
                        windows=False,
                    ),
                    "actual fallback",
                )
                await close(ws)
        h.directory_issue = None
        invalid = [
            '{"type":"inspect","targetId":"another"}',
            '{"type":"end","instance":"' + "c" * 32 + '"}',
            '{"type":"resize","cols":501,"rows":1}',
            '{"type":"resize","cols":80,"rows":24,"extra":true}',
            '{"type":"close","extra":true}',
            "not-json",
            json.dumps(body),
        ]
        for control in invalid:
            async with terminal(owner, cert) as ws:
                ready = await start(ws, body, defaultDirectory=True)
                check(
                    ready["type"] == "ready" and ready["cwd"] is None and h.ptys[-1].command is None,
                    "explicit account default",
                )
                await ws.send(control)
                check(await frame(ws) == dict(type="error", code="frame"), "invalid control")
        check(not h.received, "no control bytes")
        secret = b"synthetic-input-only"
        async with terminal(owner, cert) as ws, terminal(peer, cert) as other:
            for channel in (ws, other):
                check(
                    (await start(channel, body, defaultDirectory=True))["type"] == "ready", "independent PTY"
                )
            await ws.send(json.dumps(dict(type="resize", cols=133, rows=44)))
            await ws.send(secret)
            check(
                await asyncio.wait_for(ws.recv(), 4) == secret and h.sizes == [(133, 44)], "same PTY resized"
            )
            success(await peer.post("auth/logout"))
            check(await frame(other) == dict(type="error", code="changed"), "retired device closed")
            await ws.send(b"\x03")
            check(await asyncio.wait_for(ws.recv(), 4) == b"\x03", "unrelated owner retained")
            await close(ws)
        check(h.received == [secret, b"\x03"] and not h.unexpected, "input only")
        with closing(sqlite3.connect(central.as_uri() + "?mode=ro", uri=True)) as db:

            async def audited():
                return db.execute("SELECT count(*) FROM audit WHERE action='terminal.close'").fetchone()[
                    0
                ] == len(h.ptys)

            await eventually(audited)
            rows = db.execute(
                "SELECT action,object_id,outcome FROM audit WHERE action LIKE 'terminal.%'"
            ).fetchall()
            check(
                all(tid == body["targetId"] for _, tid, _ in rows) and len(rows) == 2 * len(h.ptys),
                "paired audit",
            )
            check(
                [r[2] for r in rows].count("frame") == len(invalid) and secret.decode() not in repr(rows),
                "static audit outcomes only",
            )
        check(not h.calls("turn/start") and not h.calls("thread/resume"), "no native write")


async def retire(root, binary, dist, port):
    h = Pane(root)
    async with service(h, root, binary, dist, port) as (owner, peer, body, cert, _, _):
        base = "targets/" + body["targetId"]
        async with terminal(owner, cert) as ws:
            check((await start(ws, body, defaultDirectory=True))["type"] == "ready", "first PTY")
            revision = (await metadata(peer, base))["revision"]
            check(success(await forget(peer, base, revision)) == {"accepted": True}, "forget")
            await ws.send(b"not-authorized")
            check(await frame(ws) == dict(type="error", code="changed"), "credential retired")
        async with terminal(peer, cert) as ws:
            denied = await start(ws, body, defaultDirectory=True)
            check(denied == dict(type="error", code="credentials"), "no credential fallback")
        check(len(h.ptys) == 1 and not h.received, "retired pending bytes discarded")


async def managed(root, binary, dist, port):
    h = Pane(root)
    async with service(h, root, binary, dist, port) as (owner, peer, body, cert, _, _):
        h.allow_create.clear()
        async with terminal(owner, cert) as ws:
            task = asyncio.create_task(start(ws, body, slot=0))
            try:
                await asyncio.wait_for(h.created_event.wait(), 6)
                async with terminal(peer, cert) as other:
                    check(
                        await start(other, body, slot=0) == dict(type="error", code="slot"), "overlap refused"
                    )
            finally:
                h.allow_create.set()
            ready = await task
            check(
                ready["type"] == "ready"
                and ready["slot"] == 1
                and not ready["resumed"]
                and ready["persistent"],
                "new default",
            )
            instance = ready["instances"]["1"]
            first = await frame(ws)
            check(first["type"] == "status" and first["state"] == "idle", "initial observation")
            await close(ws)
        async with terminal(peer, cert) as ws:
            ready = await start(ws, body, slot=0)
            check(
                ready["resumed"] and ready["instances"] == {"1": instance} and ready["cwd"] is None, "resume"
            )
            check((await frame(ws))["slots"][0]["instance"] == instance, "same instance")
            await close(ws)
        check(h.created == 1 and len(h.ptys) == 2 and not h.unexpected, "one remote creation")


async def directory(root, binary, dist, port, *, stable):
    h = Pane(root)
    if not stable:
        h.account = "apiKey"
    h.loaded.add(ACTIVE)
    h.instances[2] = "d" * 32
    async with service(h, root, binary, dist, port) as (owner, peer, body, cert, central, _):
        base = "targets/" + body["targetId"]
        personal = central.with_name(central.name + ".personal.sqlite3")

        # Establish the verified active projection explicitly. Any automatic
        # attachment belongs to the scan, never to a catalog or terminal read.
        success(await owner.post(base + "/scan"))
        resumes = list(h.calls("thread/resume"))

        async def records(snapshot=False):
            n = len(h.calls("account/read"))
            auth = len(h.auth)
            page = success(await peer.get(base + ("/active-threads" if snapshot else "/threads")))
            if snapshot:
                check({row["id"] for row in page["threads"]} == {ACTIVE}, "active list retained")
                check(len(h.calls("account/read")) == n, "no native check in active snapshot")
            check(len(h.auth) == auth, "no SSH on catalog read")
            return {r["id"]: r["terminalSlots"] for r in page["threads"] if r.get("terminalSlots")}

        check(not await records() and not await records(True), "no early metadata")
        expected = {}
        for thread in (ACTIVE, SAVED):
            async with terminal(owner, cert) as ws:
                data = dict(type="inspect", targetId=body["targetId"], epoch=body["epoch"], threadId=thread)
                response = await start(ws, data)
                check(response["type"] == "inventory" and response["slots"][0]["state"] == "idle", "observed")
                expected[thread] = response["slots"]
            check(
                await records() == expected and await records(True) == {ACTIVE: expected[ACTIVE]},
                "page fields",
            )
        with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
            check(
                db.execute("SELECT count(*) FROM thread_terminals").fetchone()[0] == (2 if stable else 0),
                "storage scope",
            )
            if stable:
                db.execute("BEGIN EXCLUSIVE")
                check(not await records(True), "busy auxiliary table must not lose active catalog")
                db.rollback()
                with db:
                    db.execute(
                        "INSERT INTO thread_deletions SELECT target,scope,thread,'user-space','actor','e',0 "
                        "FROM thread_terminals WHERE thread=?",
                        (SAVED,),
                    )
                check(await records() == {ACTIVE: expected[ACTIVE]}, "deleted record hidden")
        check(h.calls("thread/resume") == resumes, "terminal read induced a resume")
        success(await owner.post(base + "/disconnect", json={"connectionEpoch": body["epoch"]}))
        if stable:
            h.account = "other-identity"
        new = success(await owner.post(base + "/connect", json=h.enrollment(True)["credential"]))

        async def online():
            v = success(await owner.get(base + "/status"))
            return v["state"] == "online" and v["connectionEpoch"] == new["connectionEpoch"]

        await eventually(online, 10)
        success(await owner.post(base + "/scan"))
        resumes = list(h.calls("thread/resume"))
        check(not await records() and not await records(True), "new connection cannot inherit another scope")
        check(not h.ptys and not h.unexpected and h.calls("thread/resume") == resumes, "metadata only")


if __name__ == "__main__":
    main(
        __doc__,
        dict(
            input_frames=input_frames,
            retire=retire,
            managed=managed,
            stable=partial(directory, stable=True),
            transient=partial(directory, stable=False),
        ),
    )
