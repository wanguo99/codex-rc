// Lose delivery of a confirmed position. A new scroll must now read the
// current revision. Keep the service result intact through the settings race.
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const reader = readerAccess(),
  appearance = api + 'appearance'
const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['offset', 'fraction'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
let via, expected
const allow = (q) => {
  if (q.method() !== 'PUT' || q.url() !== appearance || q.headers()['x-rc-device'] !== via) return false
  const { settings, revision } = q.postDataJSON()
  return Number.isSafeInteger(revision) && settings.syncReading === expected && !settings.mutedSessions.length
}
const waiting = (p) => {
  p.catch(() => {})
  return p
}
async function run(page, writes, activate) {
  const list = waiting(page.waitForResponse(api + 'targets'))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await list).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const base =
    reader.select(
      api + 'targets/' + encodeURIComponent(target.id),
      await row.getAttribute('data-thread-id'),
    ) + '/reading?'
  const calls = []
  page.on('request', (q) => {
    if (q.url().startsWith(base)) calls.push(q)
  })
  const methods = () => calls.map((q) => q.method()).join()
  const [first] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(base)),
    activate(row.locator('.thread-row')),
  ])
  const url = first.url(),
    scoped = (q) => q.url() === url && q.headers()['x-rc-device'] === deviceId
  const move = (top, flush = false) =>
    page.locator('.chat .transcript').evaluate(
      (el, { top, flush, touch }) => {
        el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -320 }))
        el.scrollTop = top
        el.dispatchEvent(new Event('scroll'))
        if (flush) window.dispatchEvent(new Event('pagehide'))
      },
      { top, flush, touch: narrow },
    )
  const local = () => page.evaluate(() => history.state?.codexRcReadingPositions?.[0])
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1500)
  await page.waitForLoadState('networkidle')
  let committed
  await page.route(
    url,
    async (route) => {
      const q = route.request()
      if (q.method() !== 'PATCH' || !scoped(q) || !reader.permit(q)) return route.abort()
      const r = await route.fetch({ maxRedirects: 0 })
      if (r.ok()) committed = await r.json()
      await route.abort()
    },
    { times: 1 },
  )
  const [lost] = await Promise.all([
    page.waitForEvent('requestfailed', (q) => q.method() === 'PATCH' && q.url() === url),
    move(280),
  ])
  await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === null)
  check(
    'FE5.disabled.committed',
    first.ok() &&
      (await first.json()).revision === 0 &&
      committed?.revision === 1 &&
      same(committed.mark, lost.postDataJSON().mark) &&
      methods() === 'GET,PATCH' &&
      calls.every(scoped),
    '首个书签的真实提交成功，仅丢弃交付，设备尚不知道新版本',
  )
  await fixture(
    narrow,
    async (peer, peerWrites, tap) => {
      await peer.goto(origin)
      via = (await login(peer, 'admin', password, tap)).deviceId
      if (!via || via === deviceId) throw Error()
      if (narrow) await tap(button(peer, '展开导航侧栏'))
      await tap(button(peer, '系统设置'))
      const panel = peer.getByRole('dialog', { name: '系统设置', exact: true })
      await tap(panel.getByRole('tab', { name: '交互', exact: true }))
      const sync = panel.getByRole('switch', { name: '跨设备同步阅读进度' })
      async function save(value) {
        if ((await sync.isChecked()) !== value) throw Error()
        expected = value
        const [r] = await Promise.all([
          peer.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
          tap(button(panel, '保存设置')),
        ])
        if (!allow(r.request())) throw Error()
        return r
      }
      async function verify(revision) {
        const [r] = await Promise.all([
          page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'GET'),
          page.evaluate(() => window.dispatchEvent(new Event('focus'))),
        ])
        const data = await r.json()
        if (!r.ok() || data.revision !== revision || !(data.settings?.syncReading ?? true)) throw Error()
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
      }
      await tap(sync)
      const off = await save(false)
      const response = (method, skip) =>
        waiting(
          page.waitForResponse(
            (r) => r.url() === url && r.request().method() === method && r.request() !== skip,
          ),
        )
      function confirm(before, patch, after) {
        return (
          before.revision === 1 &&
          same(before.mark, committed.mark) &&
          patch.revision === 1 &&
          !same(patch.mark, before.mark) &&
          after.revision === 2 &&
          same(patch.mark, after.mark) &&
          calls.every(scoped)
        )
      }
      if (mode === 'rust') {
        await verify(off.request().postDataJSON().revision)
        const [read, write] = await Promise.all([response('GET'), response('PATCH'), move(650)])
        check(
          'FE5.disabled.blocked',
          off.status() === 422 &&
            peerWrites.filter((u) => u === appearance).length === 1 &&
            read.ok() &&
            write.ok() &&
            confirm(await read.json(), write.request().postDataJSON(), await write.json()) &&
            methods() === 'GET,PATCH,GET,PATCH',
          'Rust 关闭仍被拒绝，另一台实际核实原设置。未知书签按正常流程复核修订一后写入二，未将其算作禁用覆盖',
        )
        return
      }
      const stopped = await off.json()
      if (!off.ok() || stopped.settings.syncReading) throw Error()
      await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      // Prepare the choice before the short, real revision-read deadline.
      await tap(sync)
      const held = Promise.withResolvers(),
        release = Promise.withResolvers()
      // The application may issue a new GET from the rejection microtask.
      // Keep one exact route until the context closes, including on WebKit.
      let delayed = false
      await page.route(url, async (route) => {
        const q = route.request()
        if (!scoped(q)) return route.abort()
        if (delayed) {
          if (q.method() === 'GET' || (q.method() === 'PATCH' && reader.permit(q))) return route.continue()
          return route.abort()
        }
        if (q.method() !== 'GET') return route.abort()
        delayed = true
        const r = await route.fetch({ maxRedirects: 0 })
        held.resolve({ q, r })
        await release.promise
        await route.fulfill({ response: r })
      })
      const late = response('GET')
      try {
        const timer = setTimeout(() => held.reject(Error()), 6000).unref()
        const [{ q, r }] = await Promise.all([held.promise, move(650)])
        clearTimeout(timer)
        const earlier = await local()
        if (r.status() !== 409 || (await r.json()).code !== 'READING_SYNC_DISABLED' || !earlier.pending)
          throw Error()
        if (!narrow) await move(920, true)
        const on = await save(true)
        const settings = await on.json()
        if (!on.ok() || settings.revision !== stopped.revision + 1 || !settings.settings.syncReading)
          throw Error()
        await verify(settings.revision)
        if (narrow) await move(920, true)
        const recent = await local()
        check(
          'FE5.disabled.pending',
          recent.pending &&
            recent.change !== earlier.change &&
            !same(earlier.mark, recent.mark) &&
            methods() === 'GET,PATCH,GET' &&
            calls.every(scoped),
          narrow
            ? '另一台重开同步，新设置核实后才产生第二次滚动。当前复核请求收到的实际 409 仍未交付'
            : '第二次滚动发生在旧设置下，随后另一台重开同步，核实新设置后再交付真实拒绝',
        )
        const reread = response('GET', q),
          saved = response('PATCH')
        release.resolve()
        const result = await late
        if (result.status() !== 409 || (await result.json()).code !== 'READING_SYNC_DISABLED') throw Error()
        if (!narrow) {
          await page.waitForFunction(() => !history.state.codexRcReadingPositions[0].pending)
          await page.evaluate(() => window.dispatchEvent(new Event('online')))
          await page.waitForTimeout(1200)
          const kept = await local()
          check(
            'W12-232.read.earlier',
            kept.change === recent.change &&
              same(kept.mark, recent.mark) &&
              !kept.pending &&
              methods() === 'GET,PATCH,GET',
            '迟到的禁用 GET 使旧设置滚动不再待存，本页锚点保留，恢复无重发',
          )
          await move(1260)
        }
        const read = await reread,
          write = await saved
        const current = await read.json(),
          after = await write.json()
        await page.waitForFunction(() => history.state.codexRcReadingPositions[0].version === 2)
        const final = await local()
        check(
          narrow ? 'W12-232.read.newer' : 'W12-232.read.after',
          read.ok() &&
            write.ok() &&
            confirm(current, write.request().postDataJSON(), after) &&
            !same(after.mark, earlier.mark) &&
            same(after.mark, recent.mark) === narrow &&
            same(after.mark, final.mark) &&
            !final.pending &&
            methods() === 'GET,PATCH,GET,GET,PATCH' &&
            peerWrites.filter((u) => u === appearance).length === 2 &&
            !writes.some((u) => u === appearance),
          narrow
            ? '禁用 GET 迟到时只保留新设置下更晚的滚动，未再滚动即复核服务修订一并仅提交该位置一次'
            : '收到禁用 GET 后仅新设置下产生的新滚动可重新复核修订并提交，未复用前两次锚点',
        )
      } finally {
        release.resolve()
      }
    },
    allow,
  )
}
await pair(() => fixture(narrow, run, reader.permit))
