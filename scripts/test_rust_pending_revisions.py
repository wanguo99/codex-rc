"""P3-01. Compare two synthetic devices on an isolated SSH pending request."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, question, success
from test_rust_accounts import rotate
from test_rust_admission import refused
from test_rust_confirmation import Channel, ConfirmHost


async def revisions(t, peer):
    host = t.host
    path = t.interactions
    # Establish scan health explicitly before checking the completeness bit.
    success(await t.client.post(t.base + "/scan"))
    dormant = t.base + "/threads/" + SAVED + "/interactions"
    history = success(await peer.get(dormant))
    check(not history["attached"] and not history["pending"], "read woke saved history")
    initial = question()
    await host.inject(initial)
    first = await eventually(t.pending)
    await host.inject(initial)
    (other,) = success(await peer.get(path))["pending"]
    check(
        first["key"] == other["key"] and first["contextVersion"] != other["contextVersion"], "device binding"
    )
    check(await t.pending() == first, "exact replay revised the card")
    url = path + "/" + first["key"] + "/responses"

    def answer(card):
        return t.body(answers={"value": ["First"]}, contextVersion=card["contextVersion"])

    wrong = answer(first)
    refused(await peer.post(url, json=wrong), "INTERACTION_CHANGED")
    await t.state(wrong, "rejected")
    replacement = question()
    replacement["params"]["itemId"] = "changed-executable-id"
    await host.inject(replacement)

    async def revised():
        updated = await t.pending()
        return updated if updated and updated["contextVersion"] != first["contextVersion"] else None

    card = await eventually(revised)
    check(card["key"] == first["key"] and card["questions"] == first["questions"], "public identity")
    stale = answer(first)
    refused(await t.client.post(url, json=stale), "INTERACTION_CHANGED")
    await t.state(stale, "rejected")
    check(not host.responses and await t.pending() == card, "rejection closed revised prompt")

    async def index(keys):
        page = success(await peer.get(t.base + "/pending"))
        (row,) = page["items"]
        check(
            page["complete"] and row["threadId"] == ACTIVE,
            ("index incomplete", page["complete"], row["pendingUncertain"], row["attached"]),
        )
        check(row["pendingCount"] == 1 and row["pendingKeys"] == keys, "submitted keys or duplicate")
        check("questions" not in row and "contextVersion" not in row, "index leaked card")

    await index([card["key"]])
    body = answer(card)
    check(success(await t.client.post(url, json=body))["state"] == "awaiting_confirmation", "pending receipt")
    await index([])
    t.age(body, 61)
    receipt = await t.state(body, "unknown")
    check(success(await t.client.post(url, json=body)) == receipt, "unknown retried")
    locked = await t.pending()
    check(locked["submitted"] and locked["contextVersion"] is None, "unknown unlocked")
    await host.resolved(initial["id"])
    await t.cleared()
    await t.durable(body, "confirmed")
    check(not success(await peer.get(t.base + "/pending"))["items"], "stale attention")
    check(len(host.responses) == 1 and len(host.calls("thread/resume")) == 1, "duplicate delivery")


async def consent(t):
    meta = dict(
        codex_approval_kind="mcp_tool_call",
        tool_name="fixture",
        tool_params={"project": "hidden-value"},
        tool_params_display=[dict(name="project", display_name="项目", value="visible")],
        persist=["session", "always"],
    )
    params = dict(
        threadId=ACTIVE,
        mode="form",
        serverName="local",
        message="Allow tool?",
        requestedSchema=dict(type="object", properties={}),
        _meta=meta,
    )

    async def send(ident, fields):
        await t.host.inject(dict(id=ident, method="mcpServer/elicitation/request", params=fields))
        return await eventually(t.pending)

    before = len(t.host.responses)
    for number, extra in enumerate(
        (
            {"mode": "url"},
            {"_meta": {}},
            {"requestedSchema": {"type": "object", "properties": {"x": {}}}},
            {"_meta": dict(meta, codex_requires_user_input=True)},
            {"message": "x" * 16001},
        ),
        70,
    ):
        item = await send(number, params | extra)
        check(not item["options"] and not item.get("contextVersion"), "ordinary MCP form actionable")
        await t.host.resolved(number)
        await t.cleared()
    check(len(t.host.responses) == before, "implicit MCP response")
    for number, (choice, expected) in enumerate(
        (
            ("accept", dict(action="accept", content=None)),
            ("acceptForSession", dict(action="accept", content=None, _meta={"persist": "session"})),
            ("acceptAlways", dict(action="accept", content=None, _meta={"persist": "always"})),
            (
                "cancel",
                dict(action="cancel", content=None, _meta={"codex_approval_cancellation_reason": "user"}),
            ),
        ),
        80,
    ):
        item = await send(number, params)
        check(item["options"] == ["accept", "acceptForSession", "acceptAlways", "cancel"], "MCP options")
        check(item["approvalKind"] == "mcpTool" and "local.fixture" in item["title"], "tool identity")
        check("visible" in item["reason"] and "hidden-value" not in str(item), "MCP projection")
        url = t.interactions + "/" + item["key"] + "/responses"
        data = t.body(choice=choice, contextVersion=item["contextVersion"])
        result = success(await t.client.post(url, json=data))
        check(result["state"] == "awaiting_confirmation", "MCP request not sent")
        await t.host.resolved(number)
        await t.cleared()
        await t.durable(data, "confirmed")
        check(t.host.responses[-1] == {"id": number, "result": expected}, "MCP native choice")
    check(len(t.host.responses) == before + 4, "MCP duplicate")


class PendingHost(ConfirmHost):
    unreadable = False

    async def rpc(self, ws, method, params):
        if self.unreadable and method == "thread/read" and params["threadId"] == ACTIVE:
            return {"thread": self.meta(SAVED)}
        return await super().rpc(ws, method, params)


async def uncertainty(t):
    h = t.host
    item = question()
    item["id"] = 210
    item["params"]["itemId"] = "private-question"
    await h.inject(item)
    old = await eventually(t.pending)
    h.unreadable = True
    report = success(await t.client.post(t.base + "/scan"))
    check(report["unreadable"] == 1, "stale membership fixture")
    index = success(await t.client.get(t.base + "/pending"))
    (hint,) = index["items"]
    check(not index["complete"] and hint["pendingUncertain"] and not hint["attached"], "no uncertainty")
    check(hint["pendingCount"] == 1 and not hint["pendingKeys"], "actionable held key")
    check(old["key"] not in str(index) and "private-question" not in str(index), "content disclosed")
    unavailable = await t.client.get(t.interactions)
    check(old["key"] not in unavailable.text and "private-question" not in unavailable.text, "held contents")
    count = len(h.responses)
    attempt = t.body(answers={"value": ["First"]}, contextVersion=old["contextVersion"])
    rejected = await t.client.post(t.interactions + "/" + old["key"] + "/responses", json=attempt)
    check(rejected.is_error or rejected.json()["state"] == "rejected", "unverified reply")
    check(len(h.responses) == count, "delivery despite quarantine")
    h.unreadable = False
    success(await t.client.post(t.base + "/scan"))
    check((await eventually(t.pending))["key"] == old["key"], "lost verified card")
    await h.resolved(item["id"])
    await t.cleared()


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with PendingHost(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                async with login(url, cert.parent, password) as peer:
                    t = Channel(
                        actor,
                        host,
                        db,
                        success(await actor.post(ENROLL, json=host.enrollment(remember=False))),
                    )
                    await t.attach()
                    await revisions(t, peer)
                    await consent(t)
                    await uncertainty(t)
    print("PASS", "Rust" if binary else "Python", "pending revisions and two-device receipts", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
