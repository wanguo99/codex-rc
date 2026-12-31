"""Separate the H016 receipt, keyboard focus and Escape handling on the unchanged A page."""

import json
import re

from batch import require

CASES = {
    "desktop": (False, 1, "save"),
    "outside": (False, 1, "outside"),
    "wide-zoom": (False, 2, "save"),
    "wide-edit": (False, 2, "edit"),
    "phone-zoom": (True, 2, "save"),
    "phone-edit": (True, 2, "edit"),
}
PROBE = """
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
const button = (root, name) => root.getByRole('button',{name, exact:true})
const frames = page => page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))))
const viewport = phone ? {width:390,height:844} : {width:1280,height:800}
await withWorkspaceFixture(async ctx => {
  const {page} = ctx
  let errors = 0
  page.on('pageerror', () => errors++)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  if (phone) await button(page, '展开导航侧栏').press('Enter')
  else await button(page, '固定侧栏').press('Enter')
  await button(page, '系统设置').press('Enter')
  const panel = page.getByRole('dialog',{name:'系统设置',exact:true})
  const save = button(panel,'保存设置')
  const field = panel.getByLabel('正文宽度百分比',{exact:true})
  await save.waitFor()
  const initial = await save.elementHandle()
  const session = await page.context().newCDPSession(page)
  const release = Promise.withResolvers()
  const writes = []
  try {
    if (zoom === 2) {
      await session.send('Emulation.setPageScaleFactor',{pageScaleFactor:2})
      await page.waitForFunction(() => window.visualViewport.scale > 1.95)
    }
    const h016 = q => q.method()==='PUT' && new URL(q.url()).pathname==='/api/v2/appearance'
    page.on('request', q => { if (h016(q)) writes.push(q) })
    await page.route('**/api/v2/appearance', async route => {
      if (h016(route.request())) await release.promise
      await route.fallback()
    })
    const waiting = page.waitForRequest(h016)
    await save.press('Enter')
    const request = await waiting
    await frames(page)
    const busy = await save.isDisabled()
    if (mode === 'edit') await field.fill('66')
    if (mode === 'outside') await button(panel,'关闭设置').press('Shift+Tab')
    const outside = () => panel.evaluate(el => !el.contains(document.activeElement) && document.activeElement !== document.body)
    const moved = mode === 'edit' ? await field.evaluate(el => document.activeElement === el)
        : mode === 'outside' ? await outside() : false
    const delivered = page.waitForResponse(r => r.request() === request)
    release.resolve()
    const response = await delivered
    const data = await response.json()
    await save.and(panel.locator(':enabled')).waitFor()
    const toast = panel.getByText('已保存',{exact:true})
    if (mode !== 'edit') await toast.waitFor()
    await frames(page)
    const detail = await save.evaluate((el, prior) => ({
      same: el === prior, focused: document.activeElement === el,
      scale: window.visualViewport.scale,
      body: document.activeElement === document.body,
      available: !el.disabled && !el.closest('[inert]') && el.getClientRects().length>0,
    }), initial)
    const kept = mode === 'edit' ? (await field.inputValue()) === '66' && await field.evaluate(el => document.activeElement === el)
        : mode === 'outside' ? await outside() : false
    const saved = await toast.isVisible()
    const inside = await panel.evaluate(el => el.contains(document.activeElement))
    await page.keyboard.press('Escape')
    await frames(page)
    const closed = (await panel.count()) === 0
    if (!closed) {
      await panel.getByRole('tab',{name:'外观',exact:true}).press('Escape')
      await frames(page)
    }
    const input = request.postDataJSON()
    const result = {
      ...detail, moved, kept, busy, saved, inside, closed, reenteredOrClosed:(await panel.count())===0,
      writes:writes.length, revision:input.revision, receipt:data.revision, status:response.status(),
      paired:request===writes[0] && response.request()===request,
      returnedSettings:JSON.stringify(input.settings)===JSON.stringify(data.settings),
      actions:ctx.commandWrites.length+ctx.interactionWrites.length, errors,
      version:page.context().browser().version()
    }
    console.log('FOCUS ' + JSON.stringify(result))
    if (!(result.available && busy && writes.length===1 && result.paired && response.ok() &&
        input.revision===0 && data.revision===1 && result.returnedSettings && !errors && !result.actions &&
        Math.abs(detail.scale-zoom)<0.05 && saved===(mode!=='edit') &&
        (mode==='save' ? detail.focused : moved && kept && !detail.focused) &&
        inside===(mode!=='outside') && closed===inside && result.reenteredOrClosed)) process.exitCode=1
  } finally {
    release.resolve()
    await session.send('Emulation.setPageScaleFactor',{pageScaleFactor:1})
    await session.detach()
  }
}, {viewport,hasTouch:phone})
"""


def scenarios(tests):
    jobs = []
    for job, config in CASES.items():
        script = "supplement-focus-" + job + ".mjs"
        (tests / script).write_text("const [phone, zoom, mode] = " + json.dumps(config) + "\n" + PROBE)
        jobs.append((job, "chromium", script))
    return jobs


def analyze(job, engine, log, code):
    require(engine == "chromium" and code in (0, 1), "Unexpected browser or runner exit")
    (data,) = [json.loads(line[6:]) for line in log.splitlines() if line.startswith("FOCUS ")]
    flags = set(
        "same focused body available moved kept busy saved inside closed reenteredOrClosed paired returnedSettings".split()
    )
    numbers = {"writes", "revision", "receipt", "status", "actions", "errors"}
    require(
        set(data) == flags | numbers | {"version", "scale"}
        and all(type(data[k]) is bool for k in flags)
        and all(type(data[k]) is int for k in numbers)
        and type(data["scale"]) in (int, float)
        and 0 < data["scale"] < 10
        and re.fullmatch("[0-9.]+", data["version"]),
        "Unreviewed browser output",
    )
    _, zoom, mode = CASES[job]
    require(
        code
        or (
            data["available"]
            and data["busy"]
            and data["writes"] == 1
            and data["paired"]
            and data["status"] == 200
            and data["revision"] == 0
            and data["receipt"] == 1
            and data["returnedSettings"]
            and not data["actions"]
            and not data["errors"]
            and abs(data["scale"] - zoom) < 0.05
            and data["saved"] == (mode != "edit")
            and data["focused"] == (mode == "save")
            and (mode == "save" or data["moved"] and data["kept"])
            and data["inside"] == data["closed"] == (mode != "outside")
            and data["reenteredOrClosed"]
        ),
        "Unproven save",
    )
    return data
