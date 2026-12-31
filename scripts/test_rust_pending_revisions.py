"""P3-01. Compare two synthetic devices on an isolated SSH pending request."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, TURN, eventually, login, question, success
from test_rust_accounts import rotate
from test_rust_admission import refused
from test_rust_confirmation import Channel, ConfirmHost
from test_rust_limits import error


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


async def approvals(t):
    h = t.host
    original = len(h.responses)

    async def offer(n, method, **values):
        params = dict(threadId=ACTIVE, turnId=TURN, itemId=f"fixture-{n}") | values
        await h.inject(dict(id=n, method="item/" + method, params=params))
        return await eventually(t.pending)

    def route(row):
        return t.interactions + "/" + row["key"] + "/responses"

    async def submit(n, card, expected, **values):
        body = t.body(contextVersion=card["contextVersion"], **values)
        result = success(await t.client.post(route(card), json=body))
        check(result["state"] == "awaiting_confirmation", "no pending RPC")
        await h.resolved(n)
        await t.cleared()
        await t.durable(body, "confirmed")
        check(h.responses[-1] == dict(id=n, result=expected), "wrong reply or request id")

    for n, kind in enumerate(("humanCommand", "writeStdin"), 501):
        row = await offer(
            n,
            "commandExecution/requestApproval",
            kind=kind,
            command="fixture",
            cwd="/w",
            availableDecisions=["decline", "acceptForSession", "accept"],
        )
        check(
            row["options"]
            == (["decline", "accept"] if n == 501 else ["decline", "acceptForSession", "accept"]),
            "callback choice order",
        )
        await submit(n, row, dict(decision="decline"), choice="decline")

    for n, choice in enumerate(("accept", "decline"), 503):
        permissions = dict(
            fileSystem=dict(read=["/fixture"]), network=dict(enabled=False), extension="visible"
        )
        row = await offer(n, "permissions/requestApproval", permissions=permissions)
        check(
            row["permissions"] == permissions and row["options"] == ["accept", "decline"],
            "permission context",
        )
        grants = {} if choice == "decline" else {k: permissions[k] for k in ("fileSystem", "network")}
        await submit(n, row, dict(scope="turn", permissions=grants), choice=choice)

    title = "字" * 50
    questions = question()["params"]["questions"] + [
        dict(header="Input", question="Other?", id=title, isOther=True)
    ]
    row = await offer(505, "tool/requestUserInput", questions=questions)
    answers = {"value": ["First"], title: ["多字节标识"]}
    await submit(505, row, dict(answers={k: dict(answers=v) for k, v in answers.items()}), answers=answers)

    changes = [
        dict(path="a", diff="-x\n+y", kind=dict(type="update", move_path="b")),
        dict(path="c", diff="+z", kind=dict(type="add")),
    ]
    item = dict(type="fileChange", id="fixture-506", changes=changes)
    await h.emit("item/started", turnId=TURN, item=item)
    row = await offer(506, "fileChange/requestApproval")
    check(
        row["fileChanges"] == "修改 a → b\n新增 c" and row["diff"] == "修改 a → b\n-x\n+y\n\n新增 c\n+z",
        "ordered move and diff",
    )
    # Same public label, different ordered native path and destination.
    changes[0] = dict(changes[0], path="a → b", kind=dict(type="update"))
    await h.emit("item/fileChange/patchUpdated", turnId=TURN, itemId=item["id"], changes=changes)

    async def updated():
        view = await t.pending()
        return view if view and view["contextVersion"] != row["contextVersion"] else None

    revised = await eventually(updated)
    check(revised["diff"] == row["diff"] and revised["key"] == row["key"], "structural conflict fixture")
    refused(
        await t.client.post(route(row), json=t.body(contextVersion=row["contextVersion"], choice="accept")),
        "INTERACTION_CHANGED",
    )
    await submit(506, revised, dict(decision="cancel"), choice="cancel")
    check(
        len(h.responses) == original + 6
        and not any(h.calls(m) for m in ("turn/interrupt", "turn/start", "turn/steer")),
        "duplicate or unrelated action",
    )


async def masked(t):
    h = t.host
    request = question()
    request["id"] = 507
    prompt = dict(id="opaque", header="Only", question="Private input", isSecret=True, isOther=True)
    request["params"].update(questions=[prompt], itemId="secret-507")
    await h.inject(request)
    first = await eventually(t.pending)
    check(first["questions"][0]["isSecret"] is True, "secret flag lost")
    path = t.interactions + "/" + first["key"] + "/responses"
    old = t.body(contextVersion=first["contextVersion"], answers={"opaque": ["fixture-only"]})
    prompt["question"] = "Changed"
    await h.inject(request)

    async def changed():
        item = await t.pending()
        return item if item and item["contextVersion"] != old["contextVersion"] else None

    revised = await eventually(changed)
    before = len(h.responses)
    refused(await t.client.post(path, json=old), "INTERACTION_CHANGED")
    check(len(h.responses) == before, "stale masked answer")
    answer = "fixture-only"
    body = t.body(contextVersion=revised["contextVersion"], answers={"opaque": [answer]})
    receipt = success(await t.client.post(path, json=body))
    check(receipt["state"] == "awaiting_confirmation", "masked response")
    await h.resolved(request["id"])
    await t.cleared()
    await t.durable(body, "confirmed")
    check(
        h.responses[before:]
        == [dict(id=request["id"], result=dict(answers=dict(opaque=dict(answers=[answer]))))],
        "wrong masked reply",
    )
    check(answer not in repr(receipt) and answer not in str(dict(t.row(body))), "masked answer in receipt")
    check(not h.calls("turn/start") and not h.calls("turn/steer"), "masked answer echoed as input")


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


async def uncertainty(t, *, rust):
    h = t.host
    item = question()
    item["id"] = 210
    item["params"]["itemId"] = "private-question"
    await h.inject(item)
    old = await eventually(t.pending)
    count = len(h.responses)
    # INT-069. A missing thread and a temporarily unverifiable live card
    # must not trigger the same recovery action on the client.
    missing = str(uuid4())
    check(missing not in h.saved and missing not in h.loaded, "fixture collision")
    absent = await t.client.get(f"{t.base}/threads/{missing}/interactions")
    error(absent, 404, "HTTP_404", "missing thread")
    check(old["key"] not in absent.text and "private-question" not in absent.text, "missing contents")
    h.unreadable = True
    report = success(await t.client.post(t.base + "/scan"))
    check(report["unreadable"] == 1, "stale membership fixture")
    index = success(await t.client.get(t.base + "/pending"))
    (hint,) = index["items"]
    check(not index["complete"] and hint["pendingUncertain"] and not hint["attached"], "no uncertainty")
    check(hint["pendingCount"] == 1 and not hint["pendingKeys"], "actionable held key")
    check(old["key"] not in str(index) and "private-question" not in str(index), "content disclosed")
    unavailable = await t.client.get(t.interactions)
    if rust:
        error(unavailable, 503, "TARGET_READ_UNAVAILABLE", "temporarily unverifiable interaction")
    else:
        error(unavailable, 404, "HTTP_404", "Python reference at 100b6b2e")
        print("INT-069 Python reference difference: temporary H091 returned 404, expected 503", flush=True)
    check(old["key"] not in unavailable.text and "private-question" not in unavailable.text, "held contents")
    attempt = t.body(answers={"value": ["First"]}, contextVersion=old["contextVersion"])
    rejected = await t.client.post(t.interactions + "/" + old["key"] + "/responses", json=attempt)
    check(rejected.status_code == 200 and rejected.json()["state"] == "rejected", "unverified reply")
    check(len(h.responses) == count, "delivery despite quarantine")
    h.unreadable = False
    success(await t.client.post(t.base + "/scan"))
    check((await eventually(t.pending))["key"] == old["key"], "lost verified card")
    await h.resolved(item["id"])
    await t.cleared()
    check(len(h.responses) == count, "replayed a rejected answer after recovery")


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
                    await approvals(t)
                    await masked(t)
                    await uncertainty(t, rust=binary is not None)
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
