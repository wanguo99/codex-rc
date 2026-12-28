"""P3-03. Creation provenance, live descendant rejoin and request-scoped evidence."""

import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, CHILD, ENROLL, TURN, approval, eventually, login, success
from test_rust_accounts import rotate
from test_rust_child_approvals import GRANDCHILD, Family, command
from test_rust_confirmation import Channel


class Replay(Family):
    def __init__(self, root):
        super().__init__(root)
        self.answer = "one"
        self.replayed = []
        self.fresh = str(uuid4())
        self.create_case = "valid"
        self.end_before_read = False

    async def rpc(self, ws, method, p):
        thread = p.get("threadId")
        if method == "thread/start":
            check(p == {"cwd": self.cwd}, "unrequested create override")
            self.loaded.add(self.fresh)
            row = self.meta(self.fresh)
            if self.create_case == "wrong":
                row.update(id=str(uuid4()), cwd="/other")
            return dict(
                thread=row,
                model="model-49",
                modelProvider="fixture",
                reasoningEffort="high",
                activePermissionProfile={"id": "read-only", "private": "hidden"},
                serviceTier="fast",
            )
        if method == "thread/read" and thread == GRANDCHILD and self.end_before_read:
            self.waiting.discard(thread)
        if method == "thread/resume" and thread in self.parents:
            check(p == dict(threadId=thread, excludeTurns=True), "child transcript requested")
            self.replayed.append(thread)
            if thread == CHILD:
                await self.inject(command(thread, 490))
            return {"thread": self.meta(thread)}
        if method == "thread/items/read":
            check(
                p["threadId"] == ACTIVE and p["turnId"] == TURN and len(p["itemIds"]) == 1,
                "unscoped evidence",
            )
            ident = p["itemIds"][0]
            item = dict(id=ident, type="commandExecution", command="pwd", cwd="/recovered")
            if self.answer == "resolved":
                await self.resolved(493)
            if self.answer == "changed":
                await self.emit("item/started", threadId=ACTIVE, turnId=TURN, item=dict(item, cwd="/newer"))
            row = dict(turnId=TURN, item=item)
            return {
                "data": [dict(row, turnId="unrelated"), row] + ([row] if self.answer == "duplicate" else [])
            }
        return await super().rpc(ws, method, p)


async def exercise(t):
    h = t.host
    await t.attach()

    async def scan():
        success(await t.client.post(t.base + "/scan"))

    async def view():
        return success(await t.client.get(t.interactions))

    async def root():
        data = success(await t.client.get(t.base + "/active-threads"))
        return next(i for i in data["threads"] if i["id"] == ACTIVE)

    await scan()
    h.waiting.add(GRANDCHILD)
    h.end_before_read = True
    await scan()
    check(not h.replayed and not (await root())["pendingUncertain"], "ended wait rejoined")
    h.end_before_read = False
    h.waiting.add(GRANDCHILD)
    await scan()
    row = await root()
    check(
        row["pendingUncertain"] and row["needsAttention"] and not row["pendingKeys"],
        "missing non-actionable hint",
    )
    check(not (await view())["pending"], "waiting flag created approval")
    await scan()
    check(h.replayed == [GRANDCHILD], "child retry cooldown")
    h.waiting.clear()
    await h.emit("thread/status/changed", threadId=GRANDCHILD, status=h.meta(GRANDCHILD)["status"])
    await scan()
    check(not (await root())["pendingUncertain"], "stale hint")
    h.waiting.add(CHILD)
    await scan()
    card = await eventually(t.pending)
    check(card["approvalSource"] == "subAgent" and h.replayed == [GRANDCHILD, CHILD], "replay missing")
    await scan()
    check(h.replayed == [GRANDCHILD, CHILD], "duplicate rejoin")
    await h.resolved(490, CHILD)
    h.waiting.clear()
    await t.cleared()
    for number, case in enumerate(("one", "duplicate", "resolved", "changed"), 491):
        h.answer = case
        frame = approval()
        frame["id"] = number
        frame["params"]["itemId"] = f"item-{case}"
        del frame["params"]["cwd"]
        before = len(h.calls("thread/items/read"))
        await h.inject(frame)

        async def visible():
            return (await root())["pendingCount"] == 1

        await eventually(visible)
        data = await view()
        if case == "resolved":
            check(not data["pending"], "late read recreated request")
        else:
            (item,) = data["pending"]
            if case == "duplicate":
                check(
                    item["contextIncomplete"] and "accept" not in item["options"],
                    "ambiguous evidence approved",
                )
                await view()
            else:
                expected = "/newer" if case == "changed" else "/recovered"
                check(
                    item["cwd"] == expected and "accept" in item["options"],
                    (
                        "stale or missing command context",
                        case,
                        item.get("cwd"),
                        item.get("contextIssue"),
                        len(h.calls("thread/items/read")),
                    ),
                )
            await h.resolved(number)
            await t.cleared()
        check(len(h.calls("thread/items/read")) == before + 1, "duplicate or missing recovery")
    check(not h.responses, "unsolicited approval")
    body = t.body(cwd=h.cwd)
    created = success(await t.create(body))
    check(created["state"] == "confirmed" and created["threadId"] == h.fresh, "blank creation")
    data = success(await t.client.get(t.base + "/active-threads"))
    blank = next(i for i in data["threads"] if i["id"] == h.fresh)
    check(
        blank["model"] == "model-49"
        and blank["reasoningEffort"] == "high"
        and blank["modelProvider"] == "fixture",
        "outer settings",
    )
    check(blank["modeRevision"] and not blank.get("collaborationMode"), "first selection")
    check(
        blank["permissionProfile"] == "read-only"
        and blank["serviceTier"] == "fast"
        and "hidden" not in str(blank),
        "profile summary",
    )
    for issue in ("duplicate", "wrong"):
        h.create_case = issue
        body = t.body(cwd=h.cwd)
        result = success(await t.create(body))
        check(result["state"] == "unknown", ("ambiguous creation", issue, result["state"]))
        check(success(await t.create(body))["state"] == "unknown", "creation retried")
        blocked = await t.create(t.body(cwd=h.cwd))
        check(blocked.status_code == 409 and blocked.json()["code"] == "WRITE_REJECTED", "unreviewed create")
        reviewed = success(await t.client.post(t.record(body) + "/review"))
        check(reviewed["state"] == "unknown" and reviewed["reviewed"], "unknown creation review")
    check(len(h.calls("thread/start")) == 3 and not h.calls("turn/start"), "native creation count")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Replay(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, _):
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                await exercise(Channel(actor, host, None, link))
    print("PASS", "Rust" if binary else "Python", "child rejoin, context recovery and creation settings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
