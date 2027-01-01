// Only the synthetic fixture's first ordinary message is permitted. A real
// confirmed reading position must precede the send and its empty bookmark.
import { check, fixture, narrow, pair } from './registry_fixture.mjs'
import { firstText, matches, message, open, permit, selected } from './delivery_fixture.mjs'

let sent = false
const allow = (q) => {
  if (!permit(q)) return false
  if (q.method() !== 'POST') return true
  if (sent || q.url() !== selected + '/messages' || !message(q.postDataJSON(), firstText, null)) return false
  sent = true
  return true
}
async function run(page, writes, activate) {
  const marks = [],
    replies = []
  const reading = (q) => new URL(q.url()).pathname.endsWith('/reading')
  page.on('request', (q) => {
    if (reading(q)) marks.push(q)
  })
  page.on('response', (r) => {
    if (reading(r)) replies.push(r)
  })
  const ctx = await open(page, activate)
  const panel = page.locator('.chat .transcript')
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1500)
  await page.waitForLoadState('networkidle')
  const initial = await replies[0].json()
  const methods = () => marks.map((q) => q.method()).join()
  const authorized = () =>
    marks.every((q) => q.url() === marks[0].url() && q.headers()['x-rc-device'] === ctx.session.deviceId)
  const patch = (r) => reading(r) && r.request().method() === 'PATCH'
  const [stored] = await Promise.all([
    page.waitForResponse(patch),
    panel.evaluate((el, touch) => {
      el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -510 }))
      el.scrollTop = 440
      el.dispatchEvent(new Event('scroll'))
    }, narrow),
  ])
  const original = await stored.json()
  await page.waitForFunction(() =>
    history.state?.codexRcReadingPositions?.some((b) => b.version === 1 && !b.pending),
  )
  check(
    'FE5.send.saved',
    initial.revision === 0 &&
      initial.mark === null &&
      original.revision === 1 &&
      original.mark?.item === 'answer' &&
      stored.ok() &&
      stored.request().postDataJSON().revision === 0 &&
      methods() === 'GET,PATCH' &&
      authorized() &&
      (await panel.evaluate(
        (el) =>
          el.clientHeight > 0 && Math.abs(el.scrollTop - 440) <= 3 && !el.classList.contains('follow-latest'),
      )),
    '同一临时设备已离开底端并确认保存可测量旧位置，书签从空白变为修订一',
  )
  await ctx.input.fill(firstText)
  await ctx.send.evaluate((el) => {
    const real = window.fetch.bind(window)
    const probe = (window.readSend = { start: null, writes: 0 })
    el.addEventListener(
      'click',
      () => {
        probe.start = performance.now()
      },
      { capture: true, once: true },
    )
    window.fetch = function (path, init) {
      if (init?.method === 'PATCH' && new URL(path, location.href).pathname.endsWith('/reading')) {
        probe.writes++
        probe.ms = performance.now() - probe.start
        probe.keepalive = init.keepalive === true
      }
      return real(path, init)
    }
  })
  const [cleared, reply] = await Promise.all([
    page.waitForResponse(patch),
    page.waitForResponse(selected + '/messages'),
    activate(ctx.send),
  ])
  const status = await reply.json()
  const after = await cleared.json()
  const body = cleared.request().postDataJSON()
  await ctx.sent(1).waitFor()
  await page.waitForFunction(() =>
    history.state?.codexRcReadingPositions?.some((b) => b.mark === null && b.version === 2 && !b.pending),
  )
  const probe = await page.evaluate(() => window.readSend)
  check(
    'W12-212',
    sent &&
      reply.ok() &&
      ctx.writes.length === 1 &&
      matches(status, ctx.writes[0].operationId) &&
      ctx.writes[0].text === firstText &&
      (await ctx.sent(1).count()) === 1 &&
      cleared.ok() &&
      Object.keys(body).sort().join() === 'mark,revision' &&
      body.revision === 1 &&
      body.mark === null &&
      after.revision === 2 &&
      after.mark === null &&
      probe.writes === 1 &&
      probe.start !== null &&
      probe.ms >= 0 &&
      probe.ms < 1000 &&
      probe.keepalive &&
      authorized() &&
      methods() === 'GET,PATCH,PATCH',
    '明确发送唯一合成消息，实际回执和原生回显匹配。未等一秒保存计时，原设备仅提交含修订一和空锚点的 keepalive PATCH，原位置确认为空修订二',
  )
  const [reloaded] = await Promise.all([
    page.waitForResponse((r) => reading(r) && r.request().method() === 'GET'),
    page.reload(),
  ])
  const latest = await reloaded.json()
  await ctx.sent(1).waitFor()
  await page.waitForFunction(() => {
    const panel = document.querySelector('.chat .transcript.follow-latest')
    return panel && Math.abs(panel.scrollHeight - panel.clientHeight - panel.scrollTop) <= 3
  })
  check(
    'W12-212.reopen',
    reloaded.ok() &&
      latest.revision === 2 &&
      latest.mark === null &&
      methods() === 'GET,PATCH,PATCH,GET' &&
      authorized() &&
      (await ctx.sent(1).count()) === 1 &&
      writes.filter((u) => u === selected + '/messages').length === 1 &&
      ctx.writes.length === 1,
    '原设备刷新重新核验空书签，默认定位于最新消息，未重发消息或还原旧锚点',
  )
}
await pair(() => fixture(narrow, run, allow))
