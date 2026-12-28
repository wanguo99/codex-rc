// Only delivery is lost. Both the first save and the attempted consistency
// read reach the real service before the single synthetic message is sent.
import { check, fixture, narrow, pair } from './registry_fixture.mjs'
import { firstText, matches, message, open, permit, selected } from './delivery_fixture.mjs'

let sent = false
function allow(q) {
  if (!permit(q)) return false
  if (q.method() !== 'POST') return true
  if (sent || q.url() !== selected + '/messages' || !message(q.postDataJSON(), firstText, null)) return false
  sent = true
  return true
}
async function run(page, writes, activate) {
  const marks = []
  const hit = (q) => q.url().startsWith(selected + '/reading?')
  page.on('request', (q) => {
    if (hit(q)) marks.push(q)
  })
  const [first, ctx] = await Promise.all([page.waitForResponse(hit), open(page, activate)])
  const panel = page.locator('.chat .transcript')
  const methods = () => marks.map((q) => q.method()).join()
  const valid = (q) => q.url() === first.url() && q.headers()['x-rc-device'] === ctx.session.deviceId
  const local = () => page.evaluate(() => history.state?.codexRcReadingPositions?.[0])
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1500)
  await page.waitForLoadState('networkidle')
  async function lose(method, top) {
    let actual
    await page.route(
      first.url(),
      async (route) => {
        const q = route.request()
        if (!valid(q) || q.method() !== method || (method === 'PATCH' && !permit(q))) return route.abort()
        const r = await route.fetch({ maxRedirects: 0 })
        if (r.ok()) actual = await r.json()
        await route.abort()
      },
      { times: 1 },
    )
    const [q] = await Promise.all([
      page.waitForEvent('requestfailed', (q) => hit(q) && q.method() === method),
      panel.evaluate(
        (el, { top, touch }) => {
          el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -300 }))
          el.scrollTop = top
          el.dispatchEvent(new Event('scroll'))
        },
        { top, touch: narrow },
      ),
    ])
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    return { q, actual }
  }
  const saved = await lose('PATCH', 320)
  const unavailable = await lose('GET', 810)
  const prior = await local()
  const mark = saved.q.postDataJSON()
  const same = (a) =>
    ['turn', 'item', 'pages', 'width', 'block'].every((k) => a[k] === mark.mark[k]) &&
    ['fraction', 'offset'].every(
      (k) =>
        Math.abs(a[k] - mark.mark[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(mark.mark[k])),
    )
  check(
    'FE5.pending.confirmed',
    first.ok() &&
      (await first.json()).revision === 0 &&
      mark.revision === 0 &&
      saved.actual.revision === 1 &&
      unavailable.actual.revision === 1 &&
      same(saved.actual.mark) &&
      same(unavailable.actual.mark) &&
      prior.pending &&
      prior.version === null &&
      prior.mark.block !== mark.mark.block &&
      methods() === 'GET,PATCH,GET' &&
      marks.every(valid),
    '首个位置已实际提交，第二次滚动已向服务核过修订一。仅丢弃两笔回包，本页保留不同的待存锚点且版本未知',
  )
  await ctx.input.fill(firstText)
  const [r, w, response] = await Promise.all([
    page.waitForResponse((r) => hit(r) && r.request().method() === 'GET'),
    page.waitForResponse((r) => hit(r) && r.request().method() === 'PATCH'),
    page.waitForResponse(selected + '/messages'),
    activate(ctx.send),
  ])
  const read = await r.json(),
    cleared = await w.json(),
    patch = w.request().postDataJSON()
  await ctx.sent(1).waitFor()
  await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 2)
  const after = await local()
  check(
    'W12-212.reconcile',
    sent &&
      response.ok() &&
      ctx.writes.length === 1 &&
      matches(await response.json(), ctx.writes[0].operationId) &&
      r.ok() &&
      read.revision === 1 &&
      same(read.mark) &&
      w.ok() &&
      patch.revision === read.revision &&
      patch.mark === null &&
      cleared.revision === 2 &&
      cleared.mark === null &&
      after.mark === null &&
      !after.pending &&
      after.change !== prior.change &&
      marks.every(valid) &&
      methods() === 'GET,PATCH,GET,GET,PATCH',
    '只发一条固定合成消息，未知修订先 GET 核实收到修订一，随后仅按该修订 PATCH 空锚点。服务和本页均为修订二，未补交旧滚动',
  )
  const [fresh] = await Promise.all([page.waitForResponse(hit), page.reload()])
  const confirmed = await fresh.json()
  await ctx.sent(1).waitFor()
  await page.waitForFunction(() => {
    const el = document.querySelector('.chat .transcript.follow-latest')
    return el && Math.abs(el.scrollHeight - el.clientHeight - el.scrollTop) <= 3
  })
  check(
    'W12-212.reconciled',
    fresh.ok() &&
      confirmed.revision === 2 &&
      confirmed.mark === null &&
      marks.every(valid) &&
      methods() === 'GET,PATCH,GET,GET,PATCH,GET' &&
      ctx.writes.length === 1 &&
      writes.filter((u) => u === selected + '/messages').length === 1 &&
      (await ctx.sent(1).count()) === 1,
    '重载后默认跟随最新消息，按原范围只读空书签，消息和旧锚点均未重放',
  )
}
await pair(() => fixture(narrow, run, allow))
