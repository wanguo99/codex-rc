// A real stale PATCH must not be replayed. A delayed disabled receipt
// must also retire a second scroll made before the new settings existed.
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
const prefs = api + 'appearance'
const wait = (p) => {
  p.catch(() => undefined)
  return p
}
const bounded = (p) =>
  Promise.race([p, new Promise((_, reject) => setTimeout(() => reject(Error()), 12000).unref())])
const local = (page) => page.evaluate(() => history.state.codexRcReadingPositions[0])
const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['offset', 'fraction'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
let via, choice
function approve(q) {
  if (q.url() !== prefs || q.method() !== 'PUT' || q.headers()['x-rc-device'] !== via) return false
  const { revision, settings } = q.postDataJSON()
  return Number.isSafeInteger(revision) && settings.syncReading === choice && !settings.mutedSessions.length
}

async function select(page, activate, reader) {
  const initial = wait(page.waitForResponse(api + 'targets'))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const path = reader.select(
    api + 'targets/' + encodeURIComponent(target.id),
    await row.getAttribute('data-thread-id'),
  )
  const chat = page.locator('.chat .transcript')
  const endpoint = path + '/reading?'
  const observed = []
  page.on('request', (q) => {
    if (q.url().startsWith(endpoint)) observed.push(q)
  })
  const response = (method) =>
    wait(page.waitForResponse((r) => r.url().startsWith(endpoint) && r.request().method() === method))
  const first = response('GET')
  await activate(row.locator('.thread-row'))
  const reading = await first
  const initialPosition = await reading.json()
  const sameDevice = () =>
    observed.every((q) => q.url() === reading.url() && q.headers()['x-rc-device'] === deviceId)
  const methods = () => observed.map((q) => q.method()).join()
  const move = (top) =>
    chat.evaluate(
      (el, { top, touch }) => {
        el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
        el.scrollTop = top
        el.dispatchEvent(new Event('scroll'))
      },
      { top, touch: narrow },
    )
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1000)
  await page.waitForLoadState('networkidle')

  if (
    !reading.ok() ||
    initialPosition.revision !== 0 ||
    initialPosition.mark !== null ||
    !sameDevice() ||
    methods() !== 'GET'
  )
    throw Error()
  return { reading, move, response, sameDevice, methods, deviceId }
}
async function wake(page) {
  await page.evaluate(() => {
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('codex-rc:read-connection-restored'))
  })
  // Let a full manual-scroll save interval expire.
  await page.waitForTimeout(1200)
  return local(page)
}
const reader = readerAccess(),
  other = readerAccess()
async function run(page, writes, activate) {
  const { reading, move, response, sameDevice, methods, deviceId } = await select(page, activate, reader)
  let winner, firstPeer
  await fixture(
    narrow,
    async (peer, _, tap) => {
      const next = await select(peer, tap, other)
      firstPeer = next.deviceId
      const [first] = await Promise.all([next.response('PATCH'), next.move(260)])
      winner = await first.json()
      await peer.waitForFunction(() => history.state.codexRcReadingPositions[0].version === 1)
      check(
        'FE5.reject.peer',
        next.deviceId !== deviceId &&
          next.reading.url() === reading.url() &&
          first.ok() &&
          first.request().postDataJSON().revision === 0 &&
          winner.revision === 1 &&
          same(winner.mark, first.request().postDataJSON().mark) &&
          next.methods() === 'GET,PATCH' &&
          next.sameDevice() &&
          methods() === 'GET',
        '两台临时设备读取同一空书签，第二台先确认位置修订一，首台没有新读写',
      )
    },
    other.permit,
  )
  const [conflict] = await Promise.all([response('PATCH'), move(570)])
  const reason = await conflict.json()
  const refused = conflict.request().postDataJSON()
  const prior = await local(page)
  const retained = await wake(page)
  check(
    'W12-232.conflict',
    conflict.status() === 409 &&
      reason.code === (mode === 'rust' ? 'STALE_SCOPE' : 'READING_POSITION_CHANGED') &&
      refused.revision === 0 &&
      !same(refused.mark, winner.mark) &&
      same(retained.mark, refused.mark) &&
      retained.change === prior.change &&
      !retained.pending &&
      retained.version === null &&
      methods() === 'GET,PATCH' &&
      sameDevice(),
    mode === 'rust'
      ? '书签版本冲突真实返回 409 STALE_SCOPE。触发上线和读取恢复，原设备保留本页位置，无同号记录重发'
      : '书签版本冲突真实返回 409 READING_POSITION_CHANGED。触发上线和读取恢复，原设备保留本页位置，无同号记录重发',
  )
  async function save(top, revision, known) {
    const [r, w] = await Promise.all([response('GET'), response('PATCH'), move(top)])
    const before = await r.json(),
      after = await w.json(),
      fresh = w.request().postDataJSON()
    await page.waitForFunction((n) => history.state.codexRcReadingPositions[0].version === n, revision + 1)
    const final = await local(page)
    if (
      !r.ok() ||
      !w.ok() ||
      before.revision !== revision ||
      !same(before.mark, known) ||
      fresh.revision !== revision ||
      after.revision !== revision + 1 ||
      !same(after.mark, fresh.mark) ||
      final.pending ||
      !same(after.mark, final.mark) ||
      !sameDevice()
    )
      throw Error()
    return after.mark
  }
  const saved = await save(990, 1, winner.mark)
  check(
    'FE5.reject.rechecked',
    !same(refused.mark, saved) && !same(saved, winner.mark) && methods() === 'GET,PATCH,GET,PATCH',
    '新滚动先确认第二台实际位置，使用修订一另存新锚点为修订二，冲突旧锚点未被采用',
  )
  await fixture(
    narrow,
    async (peer, peerWrites, tap) => {
      await peer.goto(origin)
      via = (await login(peer, 'admin', password, tap)).deviceId
      if (via === firstPeer || via === deviceId) throw Error()
      if (narrow) await tap(button(peer, '展开导航侧栏'))
      await tap(button(peer, '系统设置'))
      const panel = peer.getByRole('dialog', { name: '系统设置', exact: true })
      await tap(panel.getByRole('tab', { name: '交互', exact: true }))
      const sync = panel.getByRole('switch', { name: '跨设备同步阅读进度' })
      async function set(value) {
        if ((await sync.isChecked()) === value) throw Error()
        choice = value
        await tap(sync)
        const pending = wait(peer.waitForResponse((r) => r.url() === prefs && r.request().method() === 'PUT'))
        await tap(button(panel, '保存设置'))
        const reply = await pending
        if (!approve(reply.request())) throw Error()
        if (reply.ok()) await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
        return reply
      }
      async function verify(value, revision) {
        const fresh = wait(page.waitForResponse((r) => r.url() === prefs && r.request().method() === 'GET'))
        await page.evaluate(() => window.dispatchEvent(new Event('focus')))
        const r = await fresh
        const settings = await r.json()
        await page.waitForLoadState('networkidle')
        return r.ok() && settings.revision === revision && (settings.settings?.syncReading ?? true) === value
      }

      if (mode === 'rust') {
        const disabled = await set(false)
        const original = disabled.request().postDataJSON().revision
        check(
          'FE5.reject.settings.blocked',
          disabled.status() === 422 &&
            via !== deviceId &&
            (await verify(true, original)) &&
            peerWrites.filter((u) => u === prefs).length === 1 &&
            methods() === 'GET,PATCH,GET,PATCH',
          'H016 关闭请求被 Rust 拒绝，重读确认仍启用、修订未变。未验真实关闭后的拒绝或重新开启',
        )
        return
      }
      const before = Promise.withResolvers(),
        request = Promise.withResolvers(),
        held = Promise.withResolvers(),
        release = Promise.withResolvers()
      await page.route(
        reading.url(),
        async (route) => {
          const q = route.request()
          if (!reader.permit(q) || q.method() !== 'PATCH' || q.headers()['x-rc-device'] !== deviceId)
            return route.abort()
          before.resolve(q)
          if (!(await request.promise)) return route.abort()
          const r = await route.fetch({ maxRedirects: 0 })
          held.resolve(r)
          await release.promise
          await route.fulfill({ response: r })
        },
        { times: 1 },
      )

      try {
        await move(350)
        const attempted = (await bounded(before.promise)).postDataJSON()
        await move(740)
        await page.waitForFunction(
          (block) =>
            history.state.codexRcReadingPositions[0].pending &&
            history.state.codexRcReadingPositions[0].mark?.block !== block,
          attempted.mark.block,
        )
        const old = await local(page)
        const disabled = await set(false)
        const off = await disabled.json()
        request.resolve(true)
        const raw = await bounded(held.promise)
        const error = await raw.json()
        check(
          'FE5.reject.earlier',
          via !== deviceId &&
            disabled.ok() &&
            !off.settings.syncReading &&
            attempted.revision === 2 &&
            raw.status() === 409 &&
            error.code === 'READING_SYNC_DISABLED' &&
            !same(old.mark, attempted.mark) &&
            (await verify(false, off.revision)) &&
            methods() === 'GET,PATCH,GET,PATCH,PATCH',
          '首台在旧设置下连续两次滚动，仅首条已派发。设置设备明确关闭后，首台实际写入遭拒，暂缓交付。两台核实已关闭',
        )
        const enabled = await set(true)
        const on = await enabled.json()
        if (!enabled.ok() || on.revision !== off.revision + 1 || !(await verify(true, on.revision)))
          throw Error()
        const beforeDelivery = await local(page)
        if (!beforeDelivery.pending || beforeDelivery.change !== old.change) throw Error()
        const ack = response('PATCH')
        release.resolve()
        const late = await ack
        await page.waitForFunction(() => !history.state.codexRcReadingPositions[0].pending)
        const kept = await wake(page)
        check(
          'W12-232.earlier',
          late.status() === 409 &&
            (await late.json()).code === 'READING_SYNC_DISABLED' &&
            same(kept.mark, old.mark) &&
            kept.change === old.change &&
            !kept.pending &&
            sameDevice() &&
            methods() === 'GET,PATCH,GET,PATCH,PATCH',
          '核实重新开启后交付原拒绝。旧设置下更晚的本页锚点保留，待存已撤销。再次唤醒未重读或重交旧滚动',
        )
        const final = await save(1210, 2, saved)
        check(
          'W12-232.newer',
          !same(final, old.mark) &&
            !same(final, attempted.mark) &&
            !same(final, saved) &&
            methods() === 'GET,PATCH,GET,PATCH,PATCH,GET,PATCH' &&
            peerWrites.filter((u) => u === prefs).length === 2 &&
            !writes.some((u) => u === prefs),
          '仅重新开启后的新滚动读取未改写的修订二并提交一次不同位置，真实回执和本页均为修订三',
        )
        // No settings refresh this time. The live device must pause the same
        // revision on a real disabled receipt, even if a user scrolls again.
        const again = await set(false)
        const down = await again.json()
        if (!again.ok() || down.revision !== on.revision + 1 || down.settings.syncReading) throw Error()
        const [denied] = await Promise.all([response('PATCH'), move(325)])
        const stale = denied.request().postDataJSON()
        if (denied.status() !== 409 || (await denied.json()).code !== 'READING_SYNC_DISABLED') throw Error()
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
        const removed = await local(page)
        await move(875)
        await page.waitForFunction(
          (old) => history.state.codexRcReadingPositions[0].change !== old,
          removed.change,
        )
        const paused = await wake(page)
        check(
          'W12-232.paused',
          stale.revision === 3 &&
            same(stale.mark, removed.mark) &&
            !removed.pending &&
            !paused.pending &&
            !same(removed.mark, paused.mark) &&
            methods() === 'GET,PATCH,GET,PATCH,PATCH,GET,PATCH,PATCH' &&
            sameDevice(),
          '设置设备再次关闭，首台仍按原设置提交时真实遭拒，原修订上的后续滚动只留本页。上线和恢复均无重发',
        )
        const resumed = await set(true)
        const resumedRevision = (await resumed.json()).revision
        if (!resumed.ok() || resumedRevision !== down.revision + 1 || !(await verify(true, resumedRevision)))
          throw Error()
        const dormant = await wake(page)
        if (
          dormant.pending ||
          !same(dormant.mark, paused.mark) ||
          methods() !== 'GET,PATCH,GET,PATCH,PATCH,GET,PATCH,PATCH'
        )
          throw Error()
        const current = await save(1300, 3, final)
        check(
          'W12-232.resumed',
          !same(paused.mark, current) &&
            !same(removed.mark, current) &&
            !same(final, current) &&
            methods() === 'GET,PATCH,GET,PATCH,PATCH,GET,PATCH,PATCH,GET,PATCH' &&
            peerWrites.filter((u) => u === prefs).length === 4,
          '核实新设置后旧本页位置未补交，下一次不同滚动复核上次服务位置并提交修订四',
        )
      } finally {
        request.resolve(false)
        release.resolve()
      }
    },
    approve,
  )
}
await pair(() => fixture(narrow, run, reader.permit))
