"""P3-02. Two levels of native spawn approvals share one visible root."""

import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, CHILD, ENROLL, approval, eventually, login, question, success
from test_rust_accounts import rotate
from test_rust_confirmation import Channel, ConfirmHost

GRANDCHILD = str(uuid4())


class Family(ConfirmHost):
    fault = None

    def __init__(self, root):
        super().__init__(root)
        self.parents = {CHILD: ACTIVE, GRANDCHILD: CHILD}
        self.waiting = set()
        self.loaded.update(self.parents)
        self.saved.update(self.parents)

    def meta(self, thread):
        data = super().meta(thread)
        if thread in self.parents:
            parent = self.parents[thread]
            source = dict(thread_spawn=dict(parent_thread_id=parent, depth=1 if thread == CHILD else 2))
            flags = ["waitingOnApproval"] if thread in self.waiting else []
            data.update(
                name="child-private",
                parentThreadId=parent,
                source=dict(subAgent=source),
                status=dict(type="active", activeFlags=flags),
                canAcceptDirectInput=False,
            )
        return data

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("ancestorThreadId"):
            check(params["ancestorThreadId"] == ACTIVE and params["currentAccountOnly"], "root scope")
            check(params["sourceKinds"] == ["subAgentThreadSpawn"], "wrong source")
            check(set(params["includedThreadIds"]) == set(self.parents), "partial path")
            if self.fault:
                case, self.fault = self.fault, None
                page = await super().rpc(ws, method, params)
                leaf = next(x for x in page["data"] if x["id"] == GRANDCHILD)
                if case == "parent":
                    leaf["parentThreadId"] = ACTIVE
                    leaf["source"]["subAgent"]["thread_spawn"]["parent_thread_id"] = ACTIVE
                elif case == "ended":
                    leaf["status"]["activeFlags"] = []
                elif case == "missing":
                    page["data"] = [leaf]
                elif case == "late-ended":
                    await self.emit(
                        "thread/status/changed",
                        threadId=GRANDCHILD,
                        status=dict(type="active", activeFlags=[]),
                    )
                elif case == "resolved":
                    await self.resolved(401, GRANDCHILD)
                return page
        return await super().rpc(ws, method, params)


def command(thread, number=42):
    frame = approval()
    frame["id"] = number
    frame["params"].update(threadId=thread, turnId="root-turn" if thread == ACTIVE else "child-turn")
    return frame


async def exercise(t, rust):
    h = t.host
    await t.attach()
    success(await t.client.post(t.base + "/scan"))
    index = success(await t.client.get(t.base + "/active-threads"))
    check([row["id"] for row in index["threads"]] == [ACTIVE], "child became a chat")
    check(all(row["threadId"] == ACTIVE for row in h.calls("thread/resume")), "unsolicited child resume")

    async def cards():
        return success(await t.client.get(t.interactions))["pending"]

    async def count(n):
        async def ready():
            return len(await cards()) == n

        await eventually(ready)
        return await cards()

    await h.inject(command(GRANDCHILD, 401))
    (pending,) = await count(1)
    h.waiting.add(GRANDCHILD)
    route = t.interactions + "/" + pending["key"] + "/responses"
    cases = ["parent", "ended", "missing", "resolved"]
    if rust:
        cases.insert(-1, "late-ended")
    for case in cases:
        h.fault = case
        body = t.body(choice="decline", contextVersion=pending["contextVersion"])
        receipt = success(await t.client.post(route, json=body))
        check(
            h.fault is None and receipt["state"] == "rejected" and not h.responses, ("stale child sent", case)
        )
        check(success(await t.client.get(t.record(body))) == receipt, "stale child receipt")
    h.waiting.clear()
    await count(0)
    prompt = question()
    prompt["params"]["threadId"] = CHILD
    await h.inject(prompt)
    await h.emit("item/agentMessage/delta", threadId=CHILD, delta="child-private")
    for ident in (ACTIVE, CHILD, GRANDCHILD):
        await h.inject(command(ident))
        await h.inject(command(ident))
    rows = await count(3)
    check(sum(i.get("approvalSource") == "subAgent" for i in rows) == 2, "source identity")
    check("child-private" not in str(rows), "child metadata escaped")
    await h.resolved(42, CHILD)
    left = await count(2)
    check(sum(i.get("approvalSource") == "subAgent" for i in left) == 1, "sibling removed")
    await h.resolved(42, ACTIVE)
    (item,) = await count(1)
    check(item["approvalSource"] == "subAgent" and item["contextVersion"], "child not actionable")
    h.waiting.add(GRANDCHILD)
    url = t.interactions + "/" + item["key"] + "/responses"
    answer = t.body(contextVersion=item["contextVersion"], choice="decline")
    result = success(await t.client.post(url, json=answer))
    check(result["state"] == "awaiting_confirmation", ("reply", result["state"]))
    await h.resolved(42, GRANDCHILD)
    await count(0)
    check(h.responses == [{"id": 42, "result": {"decision": "decline"}}], "extra or wrong reply")
    h.waiting.clear()

    for ident, content in ((CHILD, "child-change"), (GRANDCHILD, "grand-change")):
        await h.emit(
            "item/fileChange/patchUpdated",
            threadId=ident,
            turnId="child-turn",
            itemId="shell",
            changes=[dict(path="demo", kind=dict(type="update"), diff=content)],
        )
        event = command(ident, 43)
        event["method"] = "item/fileChange/requestApproval"
        await h.inject(event)
    rows = await count(2)
    check({r["diff"].splitlines()[-1] for r in rows} == {"child-change", "grand-change"}, "mixed evidence")
    await h.emit("thread/closed", threadId=GRANDCHILD)
    (remaining,) = await count(1)
    check(remaining["diff"].endswith("child-change"), "lost other source")
    h.parents[CHILD] = GRANDCHILD
    success(await t.client.post(t.base + "/scan"))
    await count(0)
    await h.inject(command(CHILD, 44))
    check(not await cards() and len(h.responses) == 1, "cycle revived approvals")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Family(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, _):
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                await exercise(Channel(actor, host, None, link), binary is not None)
    print("PASS", "Rust" if binary else "Python", "verified child paths, isolated evidence and replies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
