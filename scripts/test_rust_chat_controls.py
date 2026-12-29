"""P5-08 F21-140/141. Stock desktop and touch workbenches on isolated HTTPS and SSH."""

import asyncio
from functools import partial
import hashlib
import json
from pathlib import Path
import secrets

import httpx

from rust_contract import validate
from rust_diff import check, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_capabilities import Catalog
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_terminal_observations import enabled
from test_rust_workspace_frames import main


# Any other method, or a response to an unsolicited native request, fails the UI run.
READS = {
    "initialize",
    "initialized",
    "account/read",
    "account/rateLimits/read",
    "collaborationMode/list",
    "thread/list",
    "thread/loaded/list",
    "thread/read",
    TURNS,
    ITEMS,
}


class ChatHost(Catalog):
    """One attached conversation and a separate archive-only row on a pinned loopback host."""

    def __init__(self, root):
        super().__init__(root)
        self.live, self.archive = self.threads[:2]
        self.saved = {self.live}

    def meta(self, thread):
        title = "Archived fixture" if thread == self.archive else "Chat fixture"
        return super().meta(thread) | dict(name=title)

    async def rpc(self, ws, method, p):
        if method == "account/rateLimits/read":
            return {"rateLimits": {}}
        if method == "thread/list" and p["archived"]:
            check(p["currentAccountOnly"], "archive account scope")
            rows = [self.meta(self.archive) | dict(archived=True)]
            return dict(data=rows if self.archive in p.get("includedThreadIds", [self.archive]) else [])
        if method == TURNS:
            return dict(data=[turn("history")] if p["threadId"] == self.live else [])
        if method == ITEMS:
            text = "\n".join(f"Fixture line {index}" for index in range(75))
            return page("history", [item("input", "userMessage", content=[dict(type="text", text=text)])])
        result = await super().rpc(ws, method, p)
        if method == "thread/resume":
            result["collaborationMode"]["mode"] = "plan"
        return result

    async def prepare(self, owner):
        link = success(await owner.post(ENROLL, json=self.enrollment(remember=False)))
        target = Target(owner, self, None, link)
        check(success(await target.resume(0, target.body()))["state"] == "confirmed", "fixture attachment")
        # Supply a completed proposal so both the header and composer shortcuts are observable.
        proposal = item("proposal", "plan", text="## Fixture proposal\n\nReview the synthetic checklist.")
        await self.emit(
            "turn/started", threadId=self.live, turn=dict(id="plan", status="inProgress", items=[])
        )
        await self.emit("item/completed", threadId=self.live, turnId="plan", item=proposal)
        await self.emit(
            "turn/completed", threadId=self.live, turn=dict(id="plan", status="completed", items=[proposal])
        )
        await self.emit("thread/status/changed", threadId=self.live, status=dict(type="idle"))

        async def ready():
            view = success(await owner.get(target.thread(0) + "/details?section=plan"))
            thread = view["thread"]
            return (
                thread["attached"]
                and thread["collaborationMode"] == "plan"
                and thread["proposalRevision"]
                and thread["canSend"]
            )

        await eventually(ready)
        return "/api/v2/" + target.thread(0)


async def browser(dist, url, **options):
    digest = hashlib.sha256((dist / "index.html").read_bytes()).hexdigest()
    process = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_chat_controls.mjs").resolve()),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        data = json.dumps(dict(url=url, digest=digest, **options)).encode()
        records, _ = await asyncio.wait_for(process.communicate(data), 120)
        check(process.returncode == 0, "Chromium chat controls")
        # Only synthetic appearance replies cross back from Chromium, never login or WSS data.
        views = json.loads(records)
        for method, view in views:
            request = httpx.Request(method, url + "/api/v2/appearance")
            validate(httpx.Response(200, json=view, request=request))
        return views[-1][1]
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def controls(root, binary, dist, port, *, terminal=True):
    check(port not in (7002, 8001), "reserved port")
    url = f"https://127.0.0.1:{port}"
    async with ChatHost(root).listen() as host:
        check(host.port not in (7002, 8001), "reserved SSH port")
        if terminal:
            service = enabled(root, binary, dist, port)
        else:
            service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, _):
            async with login(url, cert.parent, initial) as owner:
                password = secrets.token_urlsafe(24)
                await rotate(owner, initial, password)
                check(success(await owner.get("deployment"))["sshTerminal"] is terminal, "terminal policy")
                path = await host.prepare(owner)
                before = len(host.frames)
                ssh = (len(host.auth), len(host.commands))
                view = await browser(dist, url, password=password, thread=path, terminal=terminal)
                check(success(await owner.get("appearance")) == view, "independent final snapshot")
                check((len(host.auth), len(host.commands)) == ssh, "unexpected SSH session or command")
                methods = {frame.get("method") for frame in host.frames[before:]}
                check(methods <= READS, ("non-read RPC", methods - READS))
                check(len(host.calls("thread/resume")) == 1 and not host.unexpected, "only setup attached")
                check(host.loaded == {host.live}, "archive stayed cold")
                if terminal:
                    check(any(p["archived"] for p in host.calls("thread/list")), "archive queried")
                print(f"PASS two Chromium devices, {view['revision']} synced revisions, no native writes")


if __name__ == "__main__":
    main(__doc__, dict(controls=controls, disabled=partial(controls, terminal=False)))
