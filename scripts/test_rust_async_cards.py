"""P3-03. Compare real HTTPS clients on an isolated native question stream."""

import argparse
import asyncio
import json
from contextlib import closing
import sqlite3
from pathlib import Path
import secrets
import tempfile

from codex_rc.async_questions import AsyncQuestion, parse_replies
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, TURN, approval, eventually, login, success
from test_rust_accounts import rotate
from test_rust_confirmation import Channel, ConfirmHost


class Stream(ConfirmHost):
    flags = []
    refuse = False
    external = None

    async def rpc(self, ws, method, params):
        if method == "account/read" and self.account in (None, "apiKey"):
            return {
                "account": None if self.account is None else {"type": "apiKey"},
                "requiresOpenaiAuth": False,
            }
        return await super().rpc(ws, method, params)

    async def handle(self, ws):
        # Fail one chosen steer with an explicit native RPC rejection.
        class Gate:
            def __aiter__(self):
                return ws.__aiter__()

            async def send(_, data):
                frame = json.loads(data)
                if self.refuse and frame.get("result") == {"turnId": TURN}:
                    self.refuse = False
                    if self.external is not None:
                        other, self.external = self.external, None
                        params = dict(threadId=ACTIVE, turnId=TURN, item=other)
                        await ws.send(json.dumps(dict(method="item/completed", params=params)))
                    frame = dict(id=frame["id"], error=dict(code=-32600, message="synthetic refusal"))
                await ws.send(json.dumps(frame))

        await super().handle(Gate())

    def meta(self, thread):
        row = super().meta(thread)
        if thread == ACTIVE and thread in self.loaded:
            row["status"]["activeFlags"] = self.flags
        return row


async def exercise(t, peer, database):
    h = t.host
    await t.attach()

    async def control():
        return success(await t.client.get(t.thread(0) + "/control"))

    async def cards(n, client=None):
        async def visible():
            reply = success(await (client or t.client).get(t.interactions))
            return reply if len(reply["pending"]) == n else None

        return (await eventually(visible))["pending"]

    async def post(item):
        await h.emit("item/completed", turnId=TURN, item=item)

    prompt = dict(
        id="question-49",
        type="agentMessage",
        text="fixture",
        delivery="async",
        questions=[dict(title="一", options=["甲", "乙"]), dict(title="二"), dict(title="三")],
    )

    async def verify_dismissal():
        group = dict(prompt, id="dismiss", questions=[dict(title="Choose"), dict(title="Choose")])
        await post(group)
        first, second = await cards(2)
        url = t.interactions + "/" + second["key"] + "/responses"
        params = dict(contextVersion=second["dismissVersion"], dismiss=True)
        check(second["dismissVersion"] != second["contextVersion"], "version scopes merged")

        async def changed(client, route, fields):
            result = await client.post(route, json=t.body(**fields))
            check(
                result.status_code == 409 and result.json()["code"] == "INTERACTION_CHANGED",
                ("context changed", result.status_code, result.json().get("code")),
            )

        await changed(peer, url, params)
        await changed(t.client, url, dict(params, contextVersion=second["contextVersion"]))
        await changed(
            t.client,
            url,
            dict(contextVersion=second["dismissVersion"], answers={second["questions"][0]["id"]: ["oops"]}),
        )
        for extra in [dict(choice="cancel"), dict(answers={}), dict(dismiss="true")]:
            check(
                (await t.client.post(url, json=t.body(**(params | extra)))).status_code == 422,
                "mixed dismissal",
            )
        updated = dict(group, questions=[dict(title="Choose"), dict(title="Updated")])
        await post(updated)

        async def revised():
            current = (await cards(2))[1]
            return current if current["dismissVersion"] != params["contextVersion"] else None

        updated_card = await eventually(revised)
        await changed(t.client, url, params)
        body = t.body(dismiss=True, contextVersion=updated_card["dismissVersion"])
        receipt = success(await t.client.post(url, json=body))
        check(
            receipt["state"] == "confirmed" and success(await t.client.post(url, json=body)) == receipt,
            "dismiss replay",
        )
        await post(updated)
        remaining = (await cards(1, peer))[0]
        check(remaining["key"] == first["key"], "wrong dismissal")
        await post(group)
        changed_cards = await cards(2)
        check(changed_cards[1]["key"] == second["key"], "edited prompt not restored")
        check(success(await t.client.post(url, json=body)) == receipt, "old dismissal receipt changed")
        check(await cards(2) == changed_cards, "old receipt hid edited prompt")
        await post(updated)
        await cards(1)
        await h.inject(approval())
        approval_card, blocked = await cards(2)
        check(
            not approval_card.get("dismissVersion")
            and blocked["responseDisabled"]
            and blocked["dismissVersion"],
            "approval blocking",
        )
        await changed(
            t.client,
            t.interactions + "/" + approval_card["key"] + "/responses",
            dict(dismiss=True, contextVersion=approval_card["contextVersion"]),
        )
        result = success(
            await t.client.post(
                t.interactions + "/" + blocked["key"] + "/responses",
                json=t.body(dismiss=True, contextVersion=blocked["dismissVersion"]),
            )
        )
        check(
            result["state"] == "confirmed" and await cards(1) == [approval_card], "blocking approval changed"
        )
        await h.resolved(42)
        await t.cleared()
        check(
            not h.responses and not any(h.calls(m) for m in ("turn/start", "turn/steer", "turn/interrupt")),
            "dismissal sent a native answer",
        )

    await verify_dismissal()
    await post(dict(prompt, id="plain", delivery="normal"))
    await post(dict(prompt, id="invalid", questions=[dict(title="ok"), dict(title=" ")]))
    await h.emit("item/started", turnId=TURN, item=prompt)
    check(not success(await t.client.get(t.interactions))["pending"], "incomplete prompt offered")
    await post(prompt)
    rows = await cards(3)
    expected = AsyncQuestion.cards_from_item(ACTIVE, prompt)
    check([r["key"] for r in rows] == [r.key for r in expected], "unstable group identity")
    check([r["questions"] for r in rows] == [[r.question] for r in expected], "question ordering or shape")
    check(
        all(not r["blocking"] and r["contextVersion"] and not r["responseDisabled"] for r in rows),
        "not answerable",
    )
    check(
        all(
            r["contextVersion"] != other["contextVersion"]
            for r, other in zip(rows, await cards(3, peer), strict=True)
        ),
        "device scope",
    )
    await post(prompt)
    check(rows == await cards(3), "exact replay revised or duplicated a question")
    info = (await control())["thread"]
    check(
        info["needsAttention"]
        and not info["blockingAttention"]
        and info["pendingCount"] == 3
        and info["canSend"],
        "async blocked input",
    )
    current = rows[1]
    path = t.interactions + "/" + current["key"] + "/responses"
    question = current["questions"][0]["id"]
    answer = dict(answers={question: ["合成回答"]}, contextVersion=current["contextVersion"])
    for extra in [dict(choice="decline"), dict(dismiss=True)]:
        response = await t.client.post(path, json=t.body(**answer, **extra))
        check(response.status_code == 422, "mixed response")
    check(not h.calls("turn/steer") and not h.responses, "invalid submission dispatched")
    body = t.body(**answer)
    result = success(await t.client.post(path, json=body))
    check(
        result["state"] == "confirmed" and success(await t.client.post(path, json=body)) == result,
        "async receipt",
    )
    (delivery,) = h.calls("turn/steer")
    check(
        delivery["expectedTurnId"] == TURN and delivery["clientUserMessageId"] == body["operationId"],
        "wrong input boundary",
    )
    text = delivery["input"][0]["text"]
    check(
        parse_replies(text) == [dict(answer="合成回答", question="二", questionItemId=question)],
        "native envelope",
    )
    await post(prompt)
    rest = await cards(2)
    check([i["key"] for i in rest] == [expected[0].key, expected[2].key], "answered prompt revived")
    native = expected[0].reply_text({expected[0].question["id"]: ["甲"]})

    async def preview(text):
        async def visible():
            message = (await control())["thread"].get("lastMessage")
            return message == dict(role="user", preview=text)

        await eventually(visible)

    await post(dict(type="userMessage", id="quote", content=[dict(type="text", text="quote " + native)]))
    await preview(" ".join(("quote " + native).split())[:160])
    check([r["key"] for r in await cards(2)] == [r["key"] for r in rest], "quotation retired a card")
    native = "# Context from my IDE setup:\nfixture\n## My request for Codex:\n" + native
    await post(dict(type="userMessage", id="external", content=[dict(type="text", text=native)]))
    await preview("> 一 甲")
    await post(prompt)
    check((await cards(1))[0]["key"] == expected[2].key, "terminal answer lost")
    stale = rows[0]
    url = t.interactions + "/" + stale["key"] + "/responses"
    old = t.body(answers={stale["questions"][0]["id"]: ["late"]}, contextVersion=stale["contextVersion"])
    check(success(await t.client.post(url, json=old))["state"] == "rejected", "stale card accepted")
    check(len(h.calls("turn/steer")) == 1 and not h.responses, "stale card dispatched")
    await h.inject(approval())
    initial = (await cards(2))[1]
    queued = initial["contextVersion"]
    check(queued and initial["responseDisabled"], "approval queue cannot retain a bound version")
    for idx, flag in enumerate(("waitingOnApproval", "waitingOnUserInput", "unknownFixtureFlag")):
        h.flags = [flag]
        await h.emit("thread/status/changed", status=h.meta(ACTIVE)["status"])

        async def visible():
            r = await control()
            return r if r["thread"]["flags"] == h.flags else None

        view = await eventually(visible)
        held = (await cards(2))[1]
        check(
            held["responseDisabled"] and held.get("contextVersion") == (queued if idx == 0 else None),
            "wrong approval queue eligibility",
        )
        if idx == 0:
            blocked = t.body(contextVersion=queued, answers={held["questions"][0]["id"]: ["blocked"]})
            route = t.interactions + "/" + held["key"] + "/responses"
            refusal = success(await t.client.post(route, json=blocked))
            check(
                refusal["state"] == "rejected" and len(h.calls("turn/steer")) == 1,
                "queued answer sent while blocked",
            )
        sent = t.body(text="解释", expectedTurnId=TURN, inputVersion=view["inputVersion"])
        state = success(await t.message(0, sent))["state"]
        check(state == ("confirmed" if idx < 2 else "rejected"), ("wait flags", flag, state))
        check(
            len(h.calls("turn/steer")) == min(3, idx + 2) and len(await cards(2)) == 2,
            "steer changed pending",
        )
    check(not h.responses and not h.calls("turn/start"), "implicit work or approvals")
    await h.resolved(42)
    h.flags = []
    await h.emit("thread/status/changed", status=h.meta(ACTIVE)["status"])

    async def answerable():
        card = await t.pending()
        return card if card and card.get("contextVersion") else None

    final = await eventually(answerable)
    check(final["contextVersion"] == queued and not final["responseDisabled"], "lost version after approval")
    path = t.interactions + "/" + final["key"] + "/responses"
    data = dict(answers={final["questions"][0]["id"]: ["new"]}, contextVersion=final["contextVersion"])
    body = t.body(**data)
    h.refuse = True
    failed = success(await t.client.post(path, json=body))
    check(failed["state"] == "unknown" and not h.refuse, ("refused delivery", failed["state"]))
    check(not (await t.pending())["submitted"], "explicit rejection stranded the card")
    check(success(await t.client.post(path, json=body)) == failed, "failure changed")
    check((await t.client.post(path, json=t.body(**data))).status_code == 409, "review bypassed")
    check(len(h.calls("turn/steer")) == 4, "unknown delivery replayed")
    check(success(await t.client.post(t.record(body) + "/review"))["reviewed"], "review missing")
    check(
        success(await t.client.post(path, json=t.body(**data)))["state"] == "confirmed",
        "explicit retry failed",
    )
    await t.cleared()
    check(len(h.calls("turn/steer")) == 5, "duplicate retry")

    race = dict(prompt, id="race", questions=[dict(title="Q")])
    await post(race)
    card = (await cards(1))[0]
    q = card["questions"][0]["id"]
    url = t.interactions + "/" + card["key"] + "/responses"
    body = t.body(answers={q: ["web"]}, contextVersion=card["contextVersion"])
    other = AsyncQuestion.cards_from_item(ACTIVE, race)[0].reply_text({q: ["other"]})
    h.external = dict(type="userMessage", id="other", content=[dict(type="text", text=other)])
    h.refuse = True
    failed = success(await t.client.post(url, json=body))
    check(failed["state"] == "unknown" and h.external is None, "external event confirmed our answer")
    await t.cleared()
    await post(race)
    check(success(await t.client.post(url, json=body)) == failed, "external race changed receipt")
    check(success(await t.client.post(t.record(body) + "/review"))["reviewed"], "race review missing")
    await t.cleared()
    check(len(h.calls("turn/steer")) == 6, "external race replayed")

    h.running = False
    await h.emit("turn/completed", turn=dict(id=TURN, status="completed", items=[]))
    await h.emit("thread/status/changed", status=h.meta(ACTIVE)["status"])
    idle = dict(prompt, id="idle", questions=[dict(title="闲时提问")])
    await post(idle)
    card = await eventually(answerable)
    q = card["questions"][0]["id"]
    url = t.interactions + "/" + card["key"] + "/responses"
    body = t.body(answers={q: ["start"]}, contextVersion=card["contextVersion"])
    accepted = success(await t.client.post(url, json=body))
    check(accepted["state"] == "confirmed", "idle answer not confirmed")
    check(success(await t.client.post(url, json=body)) == accepted, "idle duplicate changed receipt")
    await t.cleared()
    (start,) = h.calls("turn/start")
    check("expectedTurnId" not in start and start["clientUserMessageId"] == body["operationId"], "idle input")
    check(
        parse_replies(start["input"][0]["text"])
        == [dict(answer="start", question="闲时提问", questionItemId=q)],
        "idle envelope",
    )
    check(len(h.calls("turn/steer")) == 6 and not h.responses, "idle delivery duplicated")

    # Restore the two existing decisions in a new connection to the same account.
    # A new third card provides an ordering barrier after each replay.
    batch = dict(
        prompt, id="dismiss", questions=[dict(title=title) for title in ("Choose", "Updated", "new")]
    )

    async def replay(account, expected):
        h.loaded.clear()
        await t.switch(account)
        await t.attach()
        await post(batch)
        return await cards(expected)

    async def close(card):
        body = t.body(dismiss=True, contextVersion=card["dismissVersion"])
        path = t.interactions + "/" + card["key"] + "/responses"
        receipt = success(await t.client.post(path, json=body))
        return receipt, body

    personal = database.with_name(database.name + ".personal.sqlite3")
    (remaining,) = await replay(h.account, 1)
    check(remaining["questions"][0]["question"] == "new", "same account revived dismissed questions")
    batch["questions"][1]["title"] = "changed"
    await post(batch)
    retained, first = await cards(2)
    check(
        retained["key"] == remaining["key"] and retained["questions"][0]["question"] == "new",
        "existing question moved",
    )
    check(
        first["questions"][0]["question"] == "changed" and first["key"] != retained["key"],
        "changed question hidden",
    )
    with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
        check(
            db.execute("SELECT count(*) FROM thread_dismissals WHERE length(marker)=32").fetchone()[0] == 2,
            "wrong marker count",
        )
        db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON thread_dismissals BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END"
        )
        try:
            receipt, body = await close(first)
        finally:
            db.execute("DROP TRIGGER fail")
        check(receipt["state"] == "unknown", ("storage error", receipt["state"]))
        check(
            [c["key"] for c in await cards(2)] == [retained["key"], first["key"]],
            "failed commit hid question",
        )
        check(success(await t.client.post(t.record(body) + "/review"))["reviewed"], "storage review missing")
    api, *_ = await replay("apiKey", 3)
    receipt, _ = await close(api)
    check(receipt["state"] == "confirmed", "ephemeral dismissal")
    await post(batch)
    await cards(2)
    h.loaded.discard(ACTIVE)
    await h.inject(dict(method="thread/closed", params=dict(threadId=ACTIVE)))

    async def detached():
        return not (await control())["thread"]["attached"]

    await eventually(detached)
    await t.attach()
    await post(batch)
    check(api["key"] not in [c["key"] for c in await cards(2)], "lost same-epoch dismissal")
    current, *siblings = await replay("apiKey", 3)
    with closing(sqlite3.connect(personal.as_uri() + "?mode=ro", uri=True)) as db:
        check(
            db.execute("SELECT count(*) FROM thread_dismissals").fetchone()[0] == 2,
            "unstable identity wrote markers",
        )
    check(
        len(h.calls("turn/start")) == 1 and len(h.calls("turn/steer")) == 6 and not h.responses,
        "dismissal replay dispatched",
    )
    other = (await cards(3, peer))[0]
    check(other["key"] == current["key"], "different question on second device")
    path = t.interactions + "/" + current["key"] + "/responses"
    closing_body = t.body(dismiss=True, contextVersion=current["dismissVersion"])
    answering_body = t.body(
        answers={other["questions"][0]["id"]: ["reply"]}, contextVersion=other["contextVersion"]
    )
    results = await asyncio.gather(
        t.client.post(path, json=closing_body), peer.post(path, json=answering_body)
    )
    won = [r.json().get("state") == "confirmed" for r in results]
    check(sum(won) == 1, ("conflicting outcomes", [(r.status_code, r.json().get("state")) for r in results]))
    check(
        len(h.calls("turn/start")) == 1 + int(won[1]) and len(h.calls("turn/steer")) == 6 and not h.responses,
        "conflicting native input",
    )
    for device in (t.client, peer):
        check([c["key"] for c in await cards(2, device)] == [c["key"] for c in siblings], "siblings changed")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Stream(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, database):
            async with login(url, cert.parent, initial) as actor:
                secret = secrets.token_urlsafe(24)
                await rotate(actor, initial, secret)
                async with login(url, cert.parent, secret) as peer:
                    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                    await exercise(Channel(actor, host, None, link), peer, database)
    print("PASS", "Rust" if binary else "Python", "independent async cards, native answer and steering flags")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
