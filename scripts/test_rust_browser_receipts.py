"""P6-01 F24-107. Stock two-device browser probes against one isolated Linux candidate.

Run in a private loopback namespace with the original frontend, Chromium cache,
PYTHONPATH=backend:tests:scripts and a short, private TMPDIR outside /tmp.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, closing
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from unittest.mock import patch

import httpx

from codex_rc.async_questions import AsyncQuestion
from codex_rc.server.appearance import DEFAULT_MENU_ORDER, default_session_menu_actions
from plan_fixture import native_mode
from rust_cli import free_port
from rust_contract import finish, validate
from rust_diff import BROWSERS, ROOT, check
from rust_fixture import ACTIVE, CHILD, ENROLL, eventually, login, success
from rust_receipts_host import Host, approval, home_listing
from test_rust_admission import Target
from test_rust_live_scope import Stream
from test_rust_notice import stage
from test_rust_order_sync import USER, sync as order_sync
from test_rust_roles import create
from test_rust_workspace_frames import count, first as first_frame, profile, stream

CASES = {
    "order-sync": ("PATCH", "session-order", [1, 2]),
    "menu-sync": ("PUT", "appearance", [1, 2, 3]),
    "goal-sync": ("PATCH", "goal", ["confirmed"]),
    "plan-sync": ("PATCH", "settings", ["confirmed", "confirmed"]),
    "send-race": ("POST", "messages", ["confirmed", "rejected", "confirmed"]),
    "receipts": ("POST", "responses", ["awaiting_confirmation"] * 2 + ["confirmed"] * 2),
}


@asynccontextmanager
async def observe_http(root, port, scenario):
    """Validate real browser responses while rust_matrix still tracks this service's port."""
    origin = f"https://127.0.0.1:{port}"
    sink = root / "responses.sock"
    method, endpoint, expected = CASES[scenario]
    observed = {}

    async def collect(reader, writer):
        try:
            index, verb, path, code, body = json.loads(await reader.read())
            check(
                verb == method
                and path.startswith("/api/v2/")
                and path.endswith("/" + endpoint)
                and code == 200,
                ("unexpected browser write", verb, code),
            )
            request = httpx.Request(verb, origin + path)
            validate(httpx.Response(code, content=body, request=request))
            data = json.loads(body)
            if endpoint == "session-order":
                check(len(data) == 2 and data[0]["revision"] == data[1]["revision"], "paired revisions")
                data = data[0]
            check(index not in observed, "duplicate response")
            observed[index] = data["revision" if endpoint in ("appearance", "session-order") else "state"]
        finally:
            writer.close()

    listener = Path(__file__).with_name("rust_receipts_http.mjs").resolve()
    env = dict(NODE_OPTIONS="--import=" + listener.as_uri(), RC_PROBE_ORIGIN=origin, RC_PROBE_SINK=str(sink))
    async with asyncio.TaskGroup() as tasks:

        def accept(reader, writer):
            tasks.create_task(collect(reader, writer))

        async with await asyncio.start_unix_server(accept, path=sink):
            with patch.dict(os.environ, env):
                yield
    check(observed == dict(enumerate(expected)), ("browser responses", scenario, observed))


class Driver:
    def __init__(self, proc):
        self.proc = proc

    async def send(self, value):
        self.proc.stdin.write(value.encode() + b"\n")
        await self.proc.stdin.drain()

    async def expect(self, stage):
        check(await self.proc.stdout.readline() == stage.encode() + b"\n", ("browser stage", stage))

    async def event(self):
        return json.loads(await self.proc.stdout.readline())


@asynccontextmanager
async def browsers(dist, **params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(ROOT / "frontend/tests/browser-receipts.mjs"),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(90):
            driver = Driver(proc)
            await driver.send(json.dumps(params))
            yield driver
            check(await proc.wait() == 0, ("browser exit", params["scenario"]))
            check(not await proc.stdout.read(), "unexpected browser stage")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


def journal(t):
    rows = t.db.execute(
        "SELECT operation_id, state, actor_device, action, thread_id, target_id, origin_epoch "
        "FROM central_operations ORDER BY created_at, rowid"
    ).fetchall()
    check(all(r[5:] == (t.id, t.epoch) and r[2] for r in rows), "device and target epoch")
    return rows


async def confirmed(t, actions):
    rows = journal(t)
    check([(r[3], r[4], r[1]) for r in rows] == [(a, i, "confirmed") for a, i in actions], "journal")
    for op, state, _, action, thread, target, _ in rows:
        view = success(await t.client.get(t.record(dict(operationId=op))))
        check(
            [view[k] for k in ("operationId", "state", "action", "threadId", "targetId")]
            == [op, state, action, thread, target],
            "independent HTTP receipt",
        )
    return [r[2] for r in rows]


async def control(t):
    return success(await t.client.get(t.thread(0) + "/control"))["thread"]


async def goal_sync(t, browser):
    h = t.host

    async def read():
        data = success(await t.client.get(t.thread(0) + "/details?section=goal"))
        return data["thread"]["goalRevision"], data["goal"]["goal"]

    await browser.expect("goal-ready")
    seq, initial = await read()
    check(initial["objective"] == "Original" and initial["tokensUsed"] == 0, "initial goal")
    await h.event("thread/goal/updated", goal=dict(h.goal, tokensUsed=955, timeUsedSeconds=12))
    await browser.expect("goal-edited")
    check(h.goal["objective"] == "Revised" and h.goal["tokensUsed"] == 0, "one idle edit, stale usage")
    await h.event("thread/goal/updated", goal=dict(h.goal, tokensUsed=973, timeUsedSeconds=15))
    check(await browser.proc.wait() == 0, "two goal panels")
    final_seq, revised = await read()
    check(final_seq == seq + 2 and revised["revision"] != initial["revision"], "usage and goal revisions")
    check(
        (revised["objective"], revised["tokensUsed"], revised["timeUsedSeconds"]) == ("Revised", 973, 15),
        "same-second goal usage",
    )
    check(h.calls("thread/queue/list") == [dict(threadId=ACTIVE, limit=1)], "one idle queue check")
    check(
        h.writes() == [("thread/goal/set", dict(threadId=ACTIVE, origin="user", objective="Revised"))],
        "no implicit goal start",
    )
    await confirmed(t, [("goal", ACTIVE)])


async def send_race(t, browser, state):
    h = t.host

    def messages():
        rows = journal(t)
        check(all(r[3:5] == ("message", ACTIVE) for r in rows), "only root messages")
        return {r[0]: r[1:3] for r in rows}

    def starts(*ids):
        check(
            [(m, p["threadId"], p["clientUserMessageId"]) for m, p in h.writes()]
            == [("turn/start", ACTIVE, op) for op in ids],
            "one native start per confirmed message",
        )

    event = await browser.event()
    peer, stale = event["peer"], event["stale"]
    check(event["stage"] == "peer-started" and peer != stale, "held POST")
    starts(peer)
    first = messages()
    check(set(first) == {peer} and first[peer][0] == "confirmed", "only peer admitted")
    turn = h.active_turn
    check(turn and (await control(t))["activeTurnId"] == turn, "peer active")
    h.active_turn = None
    h.running = False
    await h.event("turn/completed", turn=dict(id=turn, status="completed", items=[]))
    await h.event("thread/status/changed", status=dict(type="idle"))

    async def idle():
        thread = await control(t)
        return thread["activeTurnId"] is None and thread["status"] == "idle"

    await eventually(idle)
    # Read RC's event projection before releasing the held POST. An idle flag
    # alone does not prove that the completed turn was retained.
    async with stream(t.client, state) as ws:
        await first_frame(ws)
        snapshot = await Stream(ws, t).select()
        completed = [row for row in snapshot["turns"] if row["id"] == turn]
        check(len(completed) == 1 and completed[0]["status"] == "completed", "peer turn completed")
        check([item.get("clientId") for item in completed[0]["items"]] == [peer], "single peer echo")
    await browser.send("peer-idle")
    await browser.expect("stale-rejected")
    starts(peer)
    after = messages()
    check(set(after) == {peer, stale} and after[peer] == first[peer], "immutable peer receipt")
    check(after[stale][0] == "rejected" and after[peer][1] != after[stale][1], "other device rejected")
    await browser.send("allow-retry")
    retry = (await browser.event())["retry"]
    check(await browser.proc.wait() == 0 and retry not in after, "manual retry")
    starts(peer, retry)
    check(messages() == {**after, retry: ("confirmed", after[stale][1])}, "same device retry only")


async def receipts(t, browser, visits):
    h = t.host
    batch = dict(
        type="agentMessage",
        id="fixture-question",
        delivery="async",
        text="Fixture question",
        questions=[
            dict(title="Choose a colour", options=["red", "blue"]),
            dict(title="Choose a shape", options=["square", "circle"]),
        ],
    )
    first, second = AsyncQuestion.cards_from_item(ACTIVE, batch)

    async def pending():
        return success(await t.client.get(t.thread(0) + "/interactions"))["pending"]

    async def item(value):
        await h.event("item/completed", turnId=h.active_turn, item=value)

    async def user(ident, text):
        await item(dict(type="userMessage", id=ident, content=[dict(type="text", text=text)]))

    async def pick(card, answer):
        await user("picked-" + card.key, card.reply_text({card.question["id"]: [answer]}))

    def declines(*ids):
        check(h.responses == [dict(id=i, result=dict(decision="decline")) for i in ids], "native replies")

    await browser.expect("subscribed")
    await count(t.client, 2)
    check((await control(t))["attached"] and not h.responses, "two subscribed devices")
    await item(batch)
    await browser.expect("batch-visible")
    check([r["key"] for r in await pending()] == [first.key, second.key], "two independent cards")
    await pick(second, "circle")
    await browser.expect("question-visible")
    check([r["key"] for r in await pending()] == [first.key], "second question resolved externally")
    await user("terminal-reply", "Use green instead")
    await browser.expect("manually-reopened")
    check([r["key"] for r in await pending()] == [first.key], "unrelated input preserves first question")
    await pick(first, "blue")
    await browser.expect("question-closed")
    check(not await pending() and not journal(t), "external replies create no operations")
    declines()
    root_request = approval(42)
    root_request["params"]["turnId"] = h.active_turn
    await h.inject(root_request)
    await browser.expect("answered")
    declines(42)
    await h.resolved(42)
    await browser.expect("root-closed")

    # A waiting child discovered after both subscriptions replays its approval on rejoin.
    h.loaded.add(CHILD)
    h.saved.add(CHILD)
    h.waiting = True
    await h.inject(dict(method="thread/started", params=dict(thread=h.meta(CHILD))))
    await browser.expect("child-visible")
    visible = success(await t.client.get(t.base + "/active-threads"))
    check([row["id"] for row in visible["threads"]] == [ACTIVE], "no separate child chat")
    check([r["approvalSource"] for r in await pending()] == ["subAgent"], "approval bound to root")
    h.waiting = False
    await h.resolved(43, CHILD)
    await browser.expect("child-closed")
    declines(42)
    h.waiting = True
    await h.inject(approval(44, CHILD))
    await browser.expect("child-answered")
    declines(42, 44)
    h.waiting = False
    await h.resolved(44, CHILD)
    await browser.expect("dismiss-ready")
    await item(dict(batch, id="fixture-dismiss"))
    await browser.expect("dismissed")
    check(not await pending(), "both dismissals synchronized")
    await browser.expect("reconciled")
    check(visits == [h.cwd, h.cwd], "SFTP browse and create-time recheck")
    check(h.calls("fs/getMetadata") == [dict(path=h.cwd)], "native directory recheck")
    check(h.created and h.writes() == [("thread/start", dict(cwd=h.cwd))], "one create, no turn")
    declines(42, 44)
    devices = await confirmed(t, [("interaction", ACTIVE)] * 4 + [("create", h.created)])
    desktop, _, mobile, _, _ = devices
    check(desktop != mobile and devices == [desktop, desktop, mobile, desktop, desktop], "operation actors")
    await count(t.client, 2)


async def menu_sync(t):
    view = success(await t.client.get("appearance"))
    settings = view["settings"]
    check(
        view["revision"] == 3 and settings["sessionMenuActions"] == default_session_menu_actions(),
        "three menu revisions, default shortcuts",
    )
    check(settings["sessionMenuOrder"] == ["rename", "pin", *DEFAULT_MENU_ORDER[2:]], "menu order")
    check(not t.host.writes() and not journal(t), "menu changes never act on a thread")


async def plan_sync(t, initial):
    expected = [
        ("thread/settings/update", dict(threadId=ACTIVE, collaborationMode=native_mode(mode)))
        for mode in ("plan", "default")
    ]
    check(t.host.mode == "default" and t.host.writes() == expected, "only two mode switches")
    final = await control(t)
    check(initial["collaborationMode"] == final["collaborationMode"] == "default", "default restored")
    check(
        initial["modeRevision"]
        and final["modeRevision"]
        and final["modeRevision"] != initial["modeRevision"],
        "fresh collaboration revision",
    )
    devices = await confirmed(t, [("settings", ACTIVE)] * 2)
    check(len(set(devices)) == 2, "independent plan editors")


async def exercise(root, binary, dist, port, scenario):
    if scenario == "receipts":
        # Only the disposable copy may have a synthetic prepared-update journal beside it.
        program = root / "codex-rc"
        shutil.copyfile(binary, program)
        with binary.open("rb") as source, program.open("rb") as copy:
            check(
                file_digest(source, "sha256").digest() == file_digest(copy, "sha256").digest(),
                "candidate copy",
            )
        binary = program
        binary.chmod(0o700)
    async with (
        Host(root, "alpha", scenario).listen() as h,
        Host(root, "beta", scenario).listen() as other,
        AsyncExitStack() as service,
    ):
        hosts = h, other
        check(all(host.port not in (7002, 8001) for host in hosts), "reserved SSH port")
        (root / "known_hosts").write_bytes(b"".join((x.root / "known_hosts").read_bytes() for x in hosts))
        admin, _, url, state, central = await service.enter_async_context(profile(root, binary, dist, port))
        landing = await admin.get(url + "/login")
        check(
            landing.status_code == 200 and landing.content == (dist / "index.html").read_bytes(),
            "candidate contains the original workbench",
        )
        _, password = await create(admin, url, state, USER)
        owner = await service.enter_async_context(login(url, state, password, USER))
        links = [
            success(await owner.post(ENROLL, json=x.enrollment(False) | dict(label=x.account))) for x in hosts
        ]
        with closing(sqlite3.connect(central.as_uri() + "?mode=ro", uri=True)) as db:
            t = Target(owner, h, db, links[0])

            async def attached():
                current = await control(t)
                return current if current["attached"] else None

            initial = await eventually(attached)
            check(not journal(t), "preloaded root without a resume operation")
            with home_listing(h) as visits:
                async with browsers(
                    dist,
                    origin=url,
                    password=password,
                    target=t.id,
                    otherTarget=links[1]["targetId"],
                    thread=ACTIVE,
                    scenario=scenario,
                ) as browser:
                    if scenario == "goal-sync":
                        await goal_sync(t, browser)
                    elif scenario == "send-race":
                        await send_race(t, browser, state)
                    elif scenario == "receipts":
                        await receipts(t, browser, visits)
                        stage(binary, "prepared", "synthetic")
                        await service.aclose()
                        await browser.expect("update-notified")
            if scenario == "menu-sync":
                await menu_sync(t)
            elif scenario == "plan-sync":
                await plan_sync(t, initial)
            if scenario != "receipts":
                await count(owner, 0)
                check(not h.responses and not visits, "unexpected replies or directory visits")
        check(not other.writes() and not other.responses, "unrelated target stayed read-only")
        for host in hosts:
            expected = [ACTIVE, CHILD] if scenario == "receipts" and host is h else [ACTIVE]
            check([p["threadId"] for p in host.calls("thread/resume")] == expected, "attachment count")
            check(len(host.auth) == 1 and not host.unexpected, ("unexpected native traffic", host.unexpected))


async def run(root, binary, dist, port, scenario):
    async with observe_http(root, port, scenario):
        if scenario == "order-sync":
            await order_sync(root, binary, dist, port)
        else:
            await exercise(root, binary, dist, port, scenario)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    dist = args.dist.resolve(strict=True)
    scratch = Path(os.environ["TMPDIR"]).resolve(strict=True)
    check(not scratch.is_relative_to("/tmp") and __debug__, "use a private test namespace and assertions")
    tempfile.tempdir = str(scratch)
    os.umask(0o077)
    env = dict(PATH=os.defpath, LANG="C.UTF-8", PLAYWRIGHT_BROWSERS_PATH=BROWSERS)
    env.update({key: str(scratch) for key in ("HOME", "TMPDIR", "TMP", "TEMP")})
    for scenario in args.case or CASES:
        print("Rust", scenario, flush=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            root = Path(tmp)
            (root / "known_hosts").touch(mode=0o600)
            port = free_port()
            check(port not in (7002, 8001), "reserved port")
            for key in ("CODEX_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
                path = root / key
                path.mkdir(mode=0o700)
                env[key] = str(path)
            with patch.dict(os.environ, env, clear=True):
                asyncio.run(run(root, binary, dist, port, scenario))
        print("PASS Rust", scenario, flush=True)
    finish()


if __name__ == "__main__":
    main()
