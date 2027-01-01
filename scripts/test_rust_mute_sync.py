"""P5-09 F22-025. Two stock workbenches and a late unmuted appearance read."""

import asyncio
import hashlib
import json
from pathlib import Path

from rust_diff import check
from rust_fixture import ACTIVE, question, success
from test_rust_intent import IntentHost
from test_rust_scopes import appearance
from test_rust_workspace_events import attach, pending
from test_rust_workspace_frames import main, profile


async def mute_sync(root, binary, dist, port):
    check(port not in (7002, 8001), "isolated HTTPS port")
    async with (
        IntentHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, _, _),
    ):
        base, scope = await attach(host, owner)
        session = dict(target=scope["target"], threadId=ACTIVE)
        path = f"{base}/threads/{ACTIVE}/interactions"
        initial = appearance(0, "dark")
        initial["settings"].update(autoInteractionPopup=True, mutedSessions=[])
        saved = success(await owner.put("appearance", json=initial))
        check(saved["revision"] == 1, "fresh appearance")

        async def outstanding():
            await pending(owner, base, [ACTIVE])
            items = success(await owner.get(path))["pending"]
            check(len(items) == 1 and not host.responses, "one unanswered question")
            return items[0]["key"], items[0]["contextVersion"]

        proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("rust_mute_sync.mjs").resolve()),
            cwd=dist.parent,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        async def send(value):
            proc.stdin.write(json.dumps(value).encode() + b"\n")
            await proc.stdin.drain()

        async def stage(name):
            check((await proc.stdout.readline()).strip() == name.encode(), ("browser stage", name))

        try:
            async with asyncio.timeout(75):
                digest = hashlib.sha256((dist / "index.html").read_bytes()).hexdigest()
                await send(dict(url=url, password=password, digest=digest, session=session))
                await stage("ready")
                host.pending = question()
                host.pending["params"]["questions"][0]["isOther"] = True
                await host.broadcast(host.pending)
                original = await outstanding()
                check(all(original), "actionable request")
                await send(original[0])
                for name, revision, muted in (
                    ("muted", 2, [session]),
                    ("reconciled", 4, [session]),
                    ("unmuted", 5, []),
                ):
                    await stage(name)
                    view = success(await owner.get("appearance"))
                    check(view["revision"] == revision, (name, "committed revision"))
                    check(view["settings"]["mutedSessions"] == muted, (name, "mute list"))
                    check(await outstanding() == original, (name, "same request and context"))
                    await send(True)
                await stage("answered")
                proc.stdin.close()
                check(await proc.wait() == 0, "browser completion")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        await pending(owner, base, [])
        check(not success(await owner.get(path))["pending"], "question resolved")
        result = {"answers": {"value": {"answers": ["fixture"]}}}
        check(host.responses == [{"id": question()["id"], "result": result}], "one matching answer")


if __name__ == "__main__":
    main(__doc__, dict(mute_sync=mute_sync))
