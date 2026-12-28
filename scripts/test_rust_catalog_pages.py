"""P2-04. Exercise real H080/H111 reads against private synthetic SSH catalogs."""

import asyncio
from contextlib import AsyncExitStack
import json
import secrets
from uuid import uuid4

from rust_contract import checked
from rust_diff import check
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success
from test_rust_accounts import USERS, rotate
from test_rust_active_catalog import Directory
from test_rust_connection_retire import stopped
from test_rust_manual_stop import settled
from test_rust_workspace_frames import main, profile

OLD, INDEX, EXTRA, LIVE, BAD, STALE, MISSING = (str(uuid4()) for _ in range(7))
NEEDLE = "Needle"
MORE = "opaque-upstream"
NAMES = {INDEX: "Indexed alpha", EXTRA: "Indexed beta", SAVED: "Path first", OLD: "Path last"}


def ids(page):
    return [row["id"] for row in page["threads"]]


def status(response, expected):
    check(response.status_code == expected, ("HTTP", expected, response.status_code))


class Catalog(Directory):
    verify = False
    deep = False

    @staticmethod
    def kind(frame):
        p = frame.get("params", {})
        if frame.get("method") == "thread/list" and p.get("sortKey") == "recency_at":
            return "supplement" if "includedThreadIds" in p else "history"
        return Directory.kind(frame)

    def lists(self):
        return [p for p in self.calls("thread/list") if p.get("sortKey") == "recency_at"]

    def meta(self, thread):
        return super().meta(thread) | {
            "name": self.account if thread == ACTIVE else NAMES.get(thread, "Other")
        }

    def page(self, p):
        cursor, search = p.get("cursor"), p.get("searchTerm")
        if self.verify:
            rows, more = [ACTIVE, SAVED, LIVE, BAD, STALE], None
        elif self.view == "browser":
            if search:
                rows, more = ([EXTRA], None) if cursor else ([INDEX], "title")
            elif cursor == "path":
                rows, more = [OLD], None
            elif cursor:
                rows, more = [SAVED], "path"
            else:
                rows, more = [ACTIVE], MORE
        elif "includedThreadIds" in p:
            # Return a wider response than requested, including an unrelated row.
            rows, more = [SAVED, EXTRA, OLD], None
        elif p.get("archived"):
            rows, more = ([OLD], None) if cursor else ([INDEX], "archive")
        elif cursor:
            rows, more = [OLD], None
        elif self.view == "long_position":
            rows, more = [ACTIVE], "S" * 4096
        else:
            rows, more = [ACTIVE], MORE
        data = []
        for ident in rows:
            # Indexed status is stale, including for never-loaded and archived rows.
            item = self.meta(ident) | {"status": {"type": "active", "activeFlags": []}}
            if self.verify and ident == ACTIVE:
                item["name"] = "outdated"
            if "includedThreadIds" in p and ident == EXTRA:
                item["ephemeral"] = True
            if self.view == "browser" and ident in (SAVED, OLD):
                item["cwd"] = "/workspace/needle/project"
            data.append(item)
        return {"data": data, "nextCursor": more}

    async def rpc(self, ws, method, params):
        if self.deep and method == "thread/loaded/list":
            n = int(params.get("cursor") or 0)
            check(params["limit"] == 100 and n < 16, "loaded scan exceeded its page budget")
            return {"data": [f"foreign-{n}-{i}" for i in range(100)], "nextCursor": str(n + 1)}
        if self.view == "overview":
            if method == "thread/turns/list":
                result = await super().rpc(ws, method, params)
                for turn in result["data"]:
                    turn.update(startedAt=1010, completedAt=1300)
                return result
            if method == "thread/items/list" or (method == "thread/list" and params.get("ancestorThreadId")):
                return {"data": []}
            if method == "thread/goal/get":
                return {"goal": None}
        if method == "account/rateLimits/read":
            return {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 20}}}}
        if method == "thread/list":
            if params.get("sortKey") == "recency_at":
                return self.page(params)
            if params.get("archived"):
                return {"data": []}
        if self.verify:
            if method == "thread/loaded/list":
                if not params.get("cursor"):
                    return {"data": [ACTIVE, MISSING], "nextCursor": "loaded"}
                return {"data": [LIVE, BAD, STALE]}
            if method == "thread/read":
                ident = params["threadId"]
                if ident == LIVE:
                    return {"thread": self.meta(LIVE) | {"status": {"type": "idle"}, "name": "fresh"}}
                if ident == BAD:
                    return {"thread": self.meta(MISSING)}
        return await super().rpc(ws, method, params)

    async def get(self, **params):
        page = success(await self.client.get(self.path_http, params=params))
        check((page["targetId"], page["epoch"]) == (self.target, self.epoch), "target generation")
        return page

    async def denied(self, **params):
        start = len(self.lists())
        status(await self.client.get(self.path_http, params=params), 409)
        check(len(self.lists()) == start, "invalid cursor reached native history")


async def cursor(h):
    query = {"limit": 2, "search": "  标题  "}
    page = await h.get(**query)
    value = page["nextCursor"]
    check(value and value != MORE and h.lists()[-1]["searchTerm"] == "标题", "scoped trimmed query")
    params = {"cursor": value, "limit": 2, "search": "标题"}
    for change in (
        {"limit": 3},
        {"search": "标题2"},
        {"search": ""},
        {"cursor": ("A" if value[0] != "A" else "B") + value[1:]},
    ):
        await h.denied(**(params | change))
    status(await h.client.get(h.path_http, params=params, headers={"X-RC-Device": str(uuid4())}), 401)
    async with login(h.url, h.state, h.password_web) as peer:
        # Mainline scopes this read to the owner. The inventory additionally
        # requires Rust to bind each continuation to the requesting device.
        response = await peer.get(h.path_http, params=params)
        status(response, 409 if h.candidate else 200)
        if not h.candidate:
            check(ids(success(response)) == [OLD], "owner's second device")
    check(ids(await h.get(**params)) == [OLD] and h.lists()[-1]["cursor"] == MORE, "native continuation")
    await stopped(h.client, h.base, h.epoch)
    success(await h.client.post(h.base + "/reconnect", json={"operationId": str(uuid4())}))
    current = await settled(h.client, h.base, "online")
    check(current["connectionEpoch"] != h.epoch, "new generation")
    await h.denied(**params)
    h.epoch = current["connectionEpoch"]
    await h.scan()
    await h.active({ACTIVE})


async def loaded(h):
    h.verify = True
    start = len(h.calls("thread/read"))
    page = await h.get()
    h.verify = False
    rows = {row["id"]: row for row in page["threads"]}
    check(page["loadedIds"] == sorted([ACTIVE, LIVE]) and not page["loadedComplete"], "partial intersection")
    check(rows[ACTIVE]["title"] == h.account and rows[ACTIVE]["attached"], "current attached summary")
    check(rows[LIVE]["title"] == "fresh" and rows[LIVE]["status"] == "idle", "fresh loaded metadata")
    for ident in (SAVED, BAD, STALE):
        row = rows[ident]
        check(row["status"] == "notLoaded" and not row["attached"] and not row["canSend"], "passive history")
    reads = h.calls("thread/read")[start:]
    check(
        {p["threadId"] for p in reads} == {ACTIVE, LIVE, BAD, STALE}
        and all(p["includeTurns"] is False for p in reads),
        "intersection only, metadata only",
    )
    await h.active({ACTIVE})


async def long_position(h):
    first = await h.get()
    token = first["nextCursor"]
    check(token and len(token) <= 4200, "legal native cursor exceeded HTTP bound")
    if h.candidate:
        check("S" * 64 not in token, "raw cursor escaped its wrapper")
    await h.denied(cursor=token, search="different")
    check(ids(await h.get(cursor=token)) == [OLD], "long native cursor could not advance")
    check(h.lists()[-1]["cursor"] == "S" * 4096, "native continuation lost precision")


async def bounded(h):
    before = len(h.calls("thread/loaded/list"))
    reads = len(h.calls("thread/read"))
    h.deep = True
    page = await h.get()
    h.deep = False
    check(len(h.calls("thread/loaded/list")) == before + 16, "unexpected loaded page count")
    check(len(h.calls("thread/read")) == reads and not page["loadedIds"], "unrelated metadata disclosed")
    check(not page["loadedComplete"] and ids(page) == [ACTIVE], "partial directory completeness")
    check(page["threads"][0]["status"] == "notLoaded", "previously attached index became writable")


async def archive(h):
    original = await h.get()
    start = len(h.calls("thread/loaded/list")), len(h.calls("thread/read"))
    first = await h.get(archived=True)
    check(ids(first) == [INDEX] and first["nextCursor"], "distinct archive")
    await h.denied(cursor=original["nextCursor"], archived=True)
    await h.denied(cursor=first["nextCursor"], archived=False)
    last = await h.get(archived=True, cursor=first["nextCursor"])
    check(ids(last) == [OLD] and not last["nextCursor"], "archive continuation")
    check(h.lists()[-1]["cursor"] == "archive" and all(p["archived"] for p in h.lists()[-2:]), "archive RPC")
    for page in (first, last):
        check(page["loadedIds"] == [] and page["loadedComplete"], "archive load projection")
        check(page["threads"][0]["status"] == "notLoaded", "archive is passive")
    check(start == (len(h.calls("thread/loaded/list")), len(h.calls("thread/read"))), "no archive load probe")


async def exact(h):
    result = await h.get(search="  " + SAVED.upper() + "  ")
    params = h.lists()[-1]
    check(ids(result) == [SAVED], "exact match even off page one")
    check(params.get("includedThreadIds") == [SAVED] and not params.get("searchTerm"), "canonical UUID")
    check(not ids(await h.get(search=MISSING)), "ignore wider exact response")
    for text in (SAVED.replace("-", ""), "🗂" * 160):
        await h.get(search=text)
        p = h.lists()[-1]
        check(p.get("searchTerm") == text and "includedThreadIds" not in p, "literal keyword")
    for query in ({"search": "x" * 161}, {"cursor": "x" * 4201}):
        status(await h.client.get(h.path_http, params=query), 422)


async def pins(h):
    original = await h.get()
    path = h.base + "/preferences"
    prefs = success(await h.client.get(path))
    pins = [ACTIVE, SAVED, EXTRA, MISSING]
    h.saved.update(pins)
    body = dict(
        connectionEpoch=h.epoch, scope=prefs["scope"], revision=prefs["revision"], data={"pins": pins}
    )
    success(await h.client.patch(path, json=body))
    h.saved.remove(MISSING)
    before = len(h.lists())
    page = await h.get()
    check(ids(page) == [ACTIVE, SAVED] and page["loadedIds"] == [ACTIVE], "only eligible cold pin")
    check(page["threads"][1]["status"] == "notLoaded", "cold pin did not inherit old activity")
    extra = h.lists()[before:]
    check(
        len(extra) == 2
        and extra[-1].get("includedThreadIds") == sorted(pins[1:])
        and extra[-1]["limit"] == 100
        and not extra[-1]["archived"],
        "one bounded supplemental request",
    )
    for cursor in (original["nextCursor"], page["nextCursor"]):
        check(cursor and ids(await h.get(cursor=cursor)) == [OLD], "unsupplemented native continuation")
    check(ids(await h.get(search="alpha")) == [ACTIVE], "no search supplement")
    check(ids(await h.get(archived=True)) == [INDEX], "no archive supplement")
    check(not any("includedThreadIds" in p for p in h.lists()[before + 2 :]), "first page only")
    async with h.hold("supplement", h.client.get(h.path_http)) as task:
        h.block = None
        await h.release(fail=True)
        fallback = success(await task)
        check(ids(fallback) == [ACTIVE] and fallback["nextCursor"], "retain primary page on pin failure")
    check(not any(p["threadId"] == SAVED for p in h.calls("thread/read")), "no cold read")
    async with h.hold("supplement", h.client.get(h.path_http, timeout=7)) as task:
        fallback = success(await asyncio.wait_for(asyncio.shield(task), 5))
        check(ids(fallback) == [ACTIVE] and fallback["nextCursor"], "retain primary page on pin timeout")
    check(ids(await h.get()) == [ACTIVE, SAVED], "late pin result polluted next request")


async def aggregate(h, other):
    async def groups(**params):
        rows = success(await h.client.get("threads", params=params))["items"]
        check(len({r["targetId"] for r in rows}) == len(rows), "unique targets")
        return {r["targetId"]: r for r in rows}

    results = await groups()
    check(set(results) == {h.target, other.target}, "both online targets")
    for host in (h, other):
        item = results[host.target]
        page = item["page"]
        check(item["available"] and item["label"] == host.account, "target label")
        check(page["targetId"] == host.target and page["epoch"] == host.epoch, "group scope")
        check(
            ids(page) == [ACTIVE] and page["threads"][0]["title"] == host.account, "same ID, distinct titles"
        )
    await other.denied(cursor=results[h.target]["page"]["nextCursor"])
    temp = secrets.token_urlsafe(24)
    success(await h.client.post(USERS, json={"username": "other", "password": temp}))
    async with login(h.url, h.state, temp, "other") as peer:
        await rotate(peer, temp, secrets.token_urlsafe(24))
        check(success(await peer.get("threads"))["items"] == [], "another owner cannot aggregate")
        status(await peer.get(h.path_http, params={"cursor": results[h.target]["page"]["nextCursor"]}), 404)
    archived = await groups(search=" prior ", archived=True)
    for host in (h, other):
        check(ids(archived[host.target]["page"]) == [INDEX], "aggregate archive scope")
        check(host.lists()[-1].get("searchTerm") == "prior", "aggregate search")
    async with h.hold("history", h.client.get("threads")) as task:
        h.block = None
        await h.release(fail=True)
        rows = {r["targetId"]: r for r in success(await task)["items"]}
        check(not rows[h.target]["available"] and rows[h.target]["page"] is None, "unavailable group")
        check(ids(rows[other.target]["page"]) == [ACTIVE], "healthy peer intact")
    # An already projected group must not escape while another group is still waiting.
    async with other.hold("history", h.client.get("threads")) as task:
        await stopped(h.client, h.base, h.epoch)
        other.block = None
        await other.release()
        rows = success(await task)["items"]
        check([r["targetId"] for r in rows] == [other.target], "omit retired group")


def scenario(case):
    async def run(root, binary, dist, port):
        async with AsyncExitStack() as stack:
            hosts = []
            for name in ("alpha", "beta") if case == aggregate else ("alpha",):
                host = await stack.enter_async_context(Catalog(root / name).listen())
                host.view = case.__name__
                host.account = name
                hosts.append(host)
            (root / "known_hosts").write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
            owner, password, url, state, _ = await stack.enter_async_context(
                profile(root, binary, dist, port)
            )
            for host in hosts:
                record = success(
                    await owner.post(ENROLL, json=host.enrollment(case == cursor) | {"label": host.account})
                )
                host.url, host.state, host.password_web = url, state, password
                host.client, host.candidate, host.dist = owner, bool(binary), dist
                host.target, host.epoch = record["targetId"], record["connectionEpoch"]
                host.base = "targets/" + host.target
                host.path_http = host.base + "/threads"
                await host.scan()
                await host.active({ACTIVE})
            await case(*hosts)
            for host in hosts:
                check(
                    all(
                        p["currentAccountOnly"] and p["useStateDbOnly"] and p["sortDirection"] == "desc"
                        for p in host.lists()
                    ),
                    "account recency index",
                )
                check(host.attached() == [ACTIVE] * (2 if case == cursor else 1), "no history resume")
                check(
                    not host.unexpected
                    and not host.responses
                    and not any(
                        host.calls(m)
                        for m in ("turn/start", "thread/start", "thread/archive", "thread/unarchive")
                    ),
                    "no native writes",
                )
        print("operations", sorted(checked), flush=True)

    return run


# The two indexes are merged by the unmodified frontend, not by H080.
# Restrict Chromium to this test's private origin. Never substitute a reply.
CHROMIUM = r"""
const assert = require("node:assert/strict")
const { chromium } = require("playwright")
const { json } = require("node:stream/consumers")
let stage = "startup"
async function run() {
  const { url, password, active, overview } = await json(process.stdin)
  const origin = new URL(url)
  assert.equal(origin.hostname, "127.0.0.1")
  assert.equal(origin.protocol, "https:")
  const browser = await chromium.launch({args:["--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]})
  try {
    const ctx = await browser.newContext({
      ignoreHTTPSErrors: true, serviceWorkers: "block", viewport: { width: 375, height: 670 }, hasTouch: true,
    })
    let blocked = false
    const continued = []
    await ctx.route("**/*", route => {
      const req = route.request()
      const dest = new URL(req.url())
      if (dest.origin !== url || !(req.method() === "GET" ||
          (req.method() === "POST" && dest.pathname === "/api/v2/auth/login"))) {
        blocked = true
        return route.abort()
      }
      if (dest.pathname.endsWith("/threads") && dest.searchParams.has("cursor")) {
        continued.push(dest.searchParams.get("search"))
      }
      return route.continue()
    })
    await ctx.routeWebSocket(dest => dest.href !== "wss://" + origin.host + "/api/v2/events", ws => {
      blocked = true
      return ws.close()
    })
    const page = await ctx.newPage()
    page.setDefaultTimeout(9000)
    stage = "login"
    await page.goto(url + "/login")
    await page.fill("#login-name", "admin")
    await page.fill("#login-password", password)
    await page.locator("button[type=submit]").click()
    const rows = page.locator(".thread-row")
    await rows.first().waitFor()
    if (overview) {
      stage = "open active session"
      await rows.filter({hasText: "alpha"}).first().click()
      await page.getByRole("button", {name:"当前会话更多操作", exact:true}).click()
      const all = page.getByRole("region", {name:"全部操作", exact:true})
      await all.getByRole("button", {name:"会话详情", exact:true}).click()
      stage = "overview"
      const dialog = page.getByRole("dialog", {name:"会话详情", exact:true})
      await dialog.getByRole("button", {name:"概览", exact:true}).click()
      const activity = await page.evaluate(() => new Date(1300 * 1000).toLocaleString())
      for (const text of ["会话：" + active, "来源：cli · idle", "最后活动：" + activity])
        await dialog.getByText(text, {exact:true}).waitFor()
      assert.ok(!blocked)
      await ctx.close()
      return
    }
    stage = "search"
    const input = page.getByRole("textbox", { name: "搜索会话" })
    await input.fill("Needle")
    await input.press("Enter")
    const row = name => rows.filter({ hasText: name }).waitFor()
    await row("Indexed alpha")
    const more = page.getByRole("button", { name: /加载更多会话/ })
    stage = "first continuation"
    await more.click()
    await row("Indexed beta")
    await row("Path first")
    assert.deepEqual(continued.sort(), ["", "Needle"])
    stage = "title exhausted"
    await more.click()
    await row("Path last")
    await row("Indexed alpha")
    await row("Indexed beta")
    await row("Path first")
    await more.waitFor({state:"hidden"})
    assert.deepEqual(continued, ["", "Needle", ""])
    assert.equal(await rows.count(), 4)
    stage = "longest term"
    const indexed = page.waitForRequest(req => {
      const target = new URL(req.url())
      return target.pathname.endsWith("/threads") && target.searchParams.get("search") === "Longest"
    })
    await input.fill("xx Longest")
    await input.press("Enter")
    await indexed
    stage = "network boundary"
    assert.ok(!blocked)
    await ctx.close()
  } finally {
    await browser.close()
  }
}
run().catch(() => { process.stdout.write(stage); process.exitCode = 1 })
"""


async def chromium(h):
    proc = await asyncio.create_subprocess_exec(
        "node",
        "-e",
        CHROMIUM,
        cwd=h.dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        data = json.dumps(
            dict(url=h.url, password=h.password_web, active=ACTIVE, overview=h.view == "overview")
        ).encode()
        result, _ = await asyncio.wait_for(proc.communicate(data), 65)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    check(proc.returncode == 0, ("Chromium", result.decode().strip()))


async def overview(h):
    row = (await h.active({ACTIVE}))[0]
    check(row["source"] == "cli" and row["status"] == "idle" and row["updatedAt"] == 1300, "latest turn time")
    await chromium(h)


async def browser(h):
    await chromium(h)
    check(sum(p.get("searchTerm") == NEEDLE for p in h.lists()) == 2, "exhausted title index not restarted")
    reads = [(p.get("searchTerm"), p["cursor"]) for p in h.lists() if p.get("cursor")]
    check(
        sorted(reads, key=lambda pair: pair[1]) == [(None, MORE), (None, "path"), (NEEDLE, "title")],
        "native dual continuation",
    )


if __name__ == "__main__":
    main(
        __doc__,
        {
            case.__name__: scenario(case)
            for case in (
                cursor,
                loaded,
                bounded,
                long_position,
                exact,
                archive,
                pins,
                aggregate,
                browser,
                overview,
            )
        },
    )
