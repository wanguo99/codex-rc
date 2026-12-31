"""019 INT-069. Distinguish H091 temporary errors and access loss on both published UIs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from candidate_controls import bound
from evidence import checked_group, context
import priority_018_web
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import target_019_web as web
import web_lab

FIXTURE = "rust-frontend/tests/workspace/interaction-denial.mjs"
SHA = "69cd94278bfa480013d71e014247cd15b4019d98e6a28bce07e9129b14c26c09"
DEVICES = ("desktop", "phone")
SUITES = {
    "original": [
        f"W18-712 denies the selected chat before a new catalog arrives · 404 · {d}" for d in DEVICES
    ],
    **{str(status): [f"H091 {status} {d}" for d in DEVICES] for status in [404, 503]},
}
outcome = bound(priority_018_web.outcome, SUITES=SUITES)
CONTROL = r"""
for (const status of [404, 503]) for (const mobile of [false, true]) {
  test('H091 ' + status + (mobile ? ' phone' : ' desktop'), () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, versions, sessionRow } = ctx
      page.setDefaultTimeout(7500)
      const info = { status, mobile, browser:page.context().browser().version(),
        step:'login', reads:[], pending:[], errors:0, actions:0 }
      const ids = new WeakMap(), rejected = new WeakSet()
      const follow = Promise.withResolvers()
      let serial = 0, denied = false, blocked = false
      const endpoint = (r, tail) => r.method() === 'GET' &&
        new URL(r.url()).pathname === '/api/v2/targets/west/' + tail
      const h091 = r => endpoint(r, 'threads/shared/interactions')
      page.on('pageerror', () => info.errors++)
      page.on('request', q => {
        if (h091(q)) ids.set(q, ++serial)
        if (q.method() === 'POST' && /\/(responses|messages|interrupt)$/.test(new URL(q.url()).pathname))
          info.actions++
      })
      page.on('response', r => {
        const q = r.request()
        if (h091(q)) info.reads.push([ids.get(q),r.status()])
        if (endpoint(q, 'pending')) info.pending.push(r.status())
      })
      function quiet() {
        assert.equal(info.errors,0)
        assert.equal(info.actions,0)
        assert.deepEqual([ctx.windowWrites,ctx.commandWrites,ctx.interactionWrites,ctx.lifecycleWrites],
          [[],[],[],[]])
      }
      const west = sessionRow('项目 B'), east = sessionRow('项目 A')
      const panel = page.locator('.reader-inline-interaction')
      const card = panel.locator('.request-card')
      const reject = card.getByRole('button', {name:'拒绝',exact:true})
      const ready = reject.and(page.locator('button:enabled'))
      const text = page.locator('.chat').getByText('项目 B 最近消息',{exact:true})
      const input = page.getByLabel('会话消息输入',{exact:true})
      const warning = page.getByText('会话授权已变化，正在重新核对目录。',{exact:true})
      const western = '尚未发送的乙方草稿', eastern = '独立甲方草稿'
      async function select(row,target) {
        await ctx.showSessionList()
        await row.locator('.thread-row').click()
        await controls.waitForLiveSelection(target,'shared')
      }
      async function checked(r) {
        assert.equal(r.status(),200)
        const data = await r.json()
        assert.equal(data.targetId,'west')
        assert.equal(data.threadId,'shared')
        assert.equal(data.epoch,versions.west.epoch)
        assert.equal(data.pending.length,1)
        assert.equal(data.pending[0].key,'same-request')
        assert.match(data.pending[0].contextVersion,/^[0-9a-f]{64}$/)
        return data.pending[0].contextVersion
      }
      try {
        await loginWorkspace(ctx)
        info.step='opening'
        const first = page.waitForResponse(r => h091(r.request()))
        await select(west,'west')
        const original = await checked(await first)
        await ready.waitFor()
        await text.waitFor()
        await input.fill(western)
        quiet()
        info.step='armed'
        await page.route(catalog, async route => {
          if (blocked && route.request().method() === 'GET') await follow.promise
          return route.fallback()
        })
        const message = '暂时无法读取此环境的 Codex 数据。'
        await page.route(detail, route => {
          const q = route.request()
          assert.ok(h091(q))
          denied = true
          blocked = status === 404
          rejected.add(q)
          return route.fulfill({status, json: status === 503
            ? {code:'TARGET_READ_UNAVAILABLE',detail:message}
            : {code:'HTTP_404',detail:'运行环境或登记记录不可用。'}})
        })
        const begin = serial
        const refused = page.waitForResponse(r => rejected.has(r.request()))
        versions.west.revision++
        ctx.publish()
        const reply = await refused
        info.failed = ids.get(reply.request())
        assert.ok(info.failed > begin && denied)
        assert.equal(reply.status(),status)
        assert.equal(reply.request().headers()['x-rc-device'],'fixture-device')
        info.step='denial'
        if (status === 404) await warning.waitFor({state:'attached'})
        else await panel.getByRole('alert').filter({hasText:'暂时无法读取此连接的 Codex 数据。'}).waitFor()
        await tick(page)
        info.snapshot = {
          cards:await card.count(), row:await west.count(), history:await text.count(),
          inputs:await input.count(), choices:await card.locator('button.option:enabled').count(),
          ready:await ready.count(), warning:await warning.isVisible(),
          historyVisible:await text.isVisible(), inputVisible:await input.isVisible(),
          inert:status===404 && await warning.evaluate(el => !!el.closest('[inert]')),
          send:await page.locator('button.send:enabled').count(),
          draft:(await input.count()) === 1 && (await input.inputValue()) === western,
          selected:controls.liveSelection?.scope?.target === 'west',
          locator:!!(await page.evaluate(() => history.state?.codexRcOpenSession)),
        }
        quiet()
        // Keep all denial requirements in the outer verdict. A failure may not
        // skip the independent checks after a fresh directory has been read.
        if(status === 503) {
          assert.equal(await reject.isDisabled(),true)
          assert.equal(await text.isVisible(),true)
          assert.equal(await card.isVisible(),true)
        }
        info.step='restore'
        await page.unroute(detail)
        const after = serial
        const recovered = page.waitForResponse(r => h091(r.request()) && ids.get(r.request()) > after)
        recovered.catch(() => undefined)
        blocked = false
        follow.resolve()
        if (status === 404) {
          await ctx.showSessionList()
          await west.waitFor()
          await select(west,'west')
        }
        const renewed = await recovered
        info.recovered = ids.get(renewed.request())
        assert.equal(await checked(renewed),original)
        await ready.waitFor()
        await text.waitFor()
        await panel.getByRole('alert').waitFor({state:'detached'})
        assert.equal(await card.count(),1)
        const expected = status === 404 ? '' : western
        info.draftRestored = await input.inputValue() === expected
        quiet()
        info.step='east'
        await select(east,'east')
        await page.locator('.chat').getByText('项目 A 最近消息',{exact:true}).waitFor()
        assert.equal(await text.count(),0)
        assert.equal(await card.count(),0)
        assert.equal(await input.inputValue(),'')
        await input.fill(eastern)
        info.step='west'
        await select(west,'west')
        await text.waitFor()
        await ready.waitFor()
        info.westDraft = await input.inputValue() === expected
        await select(east,'east')
        await page.locator('.chat').getByText('项目 A 最近消息',{exact:true}).waitFor()
        assert.equal(await input.inputValue(),eastern)
        assert.equal(await card.count(),0)
        assert.equal(await text.count(),0)
        quiet()
        info.step='complete'
      } finally {
        follow.resolve()
        console.log('H091 ' + JSON.stringify(info))
      }
    },{personal:{revision:1,settings:{autoInteractionPopup:false}},
       ...(mobile ? {hasTouch:true,viewport:{width:390,height:820}} : {})}))
}
"""


def scripts():
    original = git(ROOT, "show", read_pins(web.PINS)[FE] + ":" + FIXTURE)
    require(sha256(original).hexdigest() == SHA, "Review changed fixture")
    header = original.decode().split("for (const mobile of [false, true]) {")[0]
    return {"original": original, "control": (header + CONTROL).encode()}


def matches(row):
    denied = row["status"] == 404
    n = int(not denied)
    expected = dict(
        cards=n,
        row=n,
        history=n,
        inputs=n,
        choices=0,
        ready=0,
        warning=denied,
        draft=not denied,
        selected=not denied,
        locator=not denied,
        historyVisible=not denied,
        inputVisible=not denied,
        inert=False,
        send=0,
    )
    return (
        row["step"] == "complete"
        and row["snapshot"] == expected
        and row["draftRestored"]
        and row["westDraft"]
        and not row["actions"]
        and not row["errors"]
        and row["pending"]
        and set(row["pending"]) == {200}
        and row["failed"] < row["recovered"]
        and [row["failed"], row["status"]] in row["reads"]
        and [row["recovered"], 200] in row["reads"]
    )


def parse(name, text, code):
    counts = outcome(name, text, code)
    if name == "original":
        return dict(tap=counts, state="failed" if code else "passed")
    observations = [json.loads(value) for value in re.findall(r"^# H091 (.+)$", text, re.M)]
    require(len(observations) == 2, "Partial observations")
    for mobile, row in enumerate(observations):
        require(row["status"] == int(name) and row["mobile"] is bool(mobile), "Unexpected input")
        require(
            set(row)
            <= {
                "status",
                "mobile",
                "browser",
                "step",
                "reads",
                "pending",
                "errors",
                "actions",
                "failed",
                "recovered",
                "snapshot",
                "draftRestored",
                "westDraft",
            }
            and row["step"] in ("login", "opening", "armed", "denial", "restore", "east", "west", "complete")
            and re.fullmatch(r"\d+(?:\.\d+){1,3}", row["browser"]),
            "Unknown report",
        )
        require(
            all(
                type(n) is int and n >= 0
                for n in [
                    row["actions"],
                    row["errors"],
                    row.get("failed", 0),
                    row.get("recovered", 0),
                    *row["pending"],
                    *(n for pair in row["reads"] for n in pair),
                ]
            )
            and all(len(pair) == 2 for pair in row["reads"]),
            "Bad counter",
        )
        snap = row.get("snapshot", {})
        require(
            set(snap)
            <= {
                "cards",
                "row",
                "history",
                "inputs",
                "choices",
                "ready",
                "warning",
                "draft",
                "selected",
                "locator",
                "historyVisible",
                "inputVisible",
                "inert",
                "send",
            }
            and all(type(n) in (bool, int) for n in snap.values())
            and all(type(row.get(k, False)) is bool for k in ("draftRestored", "westDraft")),
            "Unsafe values",
        )
    state = "failed" if code else "passed" if all(matches(row) for row in observations) else "difference"
    return dict(tap=counts, state=state, observations=observations)


def execute(matrix, folder, browsers, journal):
    require(digest(web.PINS) == web.PINS_SHA, "Expect frozen 019")
    pins = read_pins(web.PINS)
    source = context(matrix, pins)
    public = json.loads((ROOT / "docs/acceptance/019/matrix.json").read_bytes())
    require(public["batch"] == source[0]["batch"], "Wrong batch")
    journal.data.update(batch=public["batch"], pins=pins, runner=digest(Path(__file__)))
    fixtures = scripts()
    for group in "AB":
        journal.phase = "prepare-" + group
        target, proof = checked_group(matrix, source, group)
        require(proof == public["groups"][group], "Wrong group")
        journal.data["groups"][group] = {k: proof[k] for k in ("frontendSha256", "binarySha256", "run")}
        journal.save("running")
        with TemporaryDirectory(dir=folder) as tmp:
            src, dist = web_lab.setup_web(Path(tmp) / "lab", matrix, pins, target, group)
            base = src / "frontend/tests/workspace"
            for key, script in fixtures.items():
                with (base / ("h091-" + key + ".mjs")).open("xb") as stream:
                    stream.write(script)
            for key in journal.keys:
                selected, name, engine, _ = key
                if selected != group:
                    continue
                journal.phase = "probe"
                journal.emit(key, "started")
                require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed Web")
                pattern = "^(?:" + "|".join(map(re.escape, SUITES[name])) + ")$"
                script = base / ("h091-" + ("original" if name == "original" else "control") + ".mjs")
                label = "-".join(key)
                cmd = [
                    "node",
                    "--test",
                    "--test-concurrency=1",
                    "--test-name-pattern=" + pattern,
                    str(script),
                ]
                proc = web_lab.run_browser(src, browsers, folder, engine, label, cmd)
                log = folder / (label + ".log")
                row = dict(exit=proc.returncode, script=digest(script), log=digest(log))
                try:
                    row.update(parse(name, log.read_text(), proc.returncode))
                except (ValueError, TypeError, KeyError):
                    row.update(state="invalid-report")
                journal.emit(key, **row)
                print(label, row["state"], flush=True)
            require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed Web")


def inputs(engines):
    require(
        engines and set(engines) <= set(web_lab.ENGINES) and len(set(engines)) == len(engines),
        "Unknown browser",
    )
    return [(g, n, e, "mixed") for g in "AB" for e in engines for n in SUITES]


run = bound(web.run, inputs=inputs, execute=execute)
if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--engines", nargs="+", choices=web_lab.ENGINES, default=["chromium"])
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    raise SystemExit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            args.browsers.resolve(strict=True),
            args.engines,
        )
    )
