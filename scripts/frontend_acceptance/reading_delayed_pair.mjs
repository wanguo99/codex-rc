// The two devices see the same account through separate browser sessions.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const watched = (p) => {
  p.catch(() => undefined)
  return p
}
const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['offset', 'fraction'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
const active = new Set()
let saved, scope
const goal = 426
async function open(firstDevice) {
  const { select, permit } = readerAccess()
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const initial = watched(page.waitForResponse(api + 'targets'))
      const held = Promise.withResolvers()
      const delivered = Promise.withResolvers()
      const issued = []
      await page.route('**/targets/*/preferences', async (route) => {
        const q = route.request()
        if (q.method() !== 'GET' || new URL(q.url()).origin !== origin) return route.fallback()
        const r = await route.fetch({ maxRedirects: 0 })
        held.resolve({ r, q })
        await delivered.promise
        await route.fulfill({ response: r })
      })
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      if (!deviceId) throw Error()
      active.add(deviceId)
      const target = (await (await initial).json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      const id = await row.getAttribute('data-thread-id')
      const base = api + 'targets/' + encodeURIComponent(target.id)
      const path = select(base, id)
      const endpoint = path + '/reading?'
      const chat = page.locator('.chat .transcript')
      const local = () => page.evaluate(() => history.state?.codexRcReadingPositions?.[0])
      const calls = () => issued.map((q) => q.method()).join()
      const response = (method) =>
        watched(page.waitForResponse((r) => r.url().startsWith(endpoint) && r.request().method() === method))
      page.on('request', (q) => {
        if (q.url().startsWith(endpoint)) issued.push(q)
      })
      const head = watched(page.waitForResponse((r) => r.url().startsWith(path + '/transcript?')))
      await activate(row.locator('.thread-row'))
      const historyPage = await (await head).json()
      await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1000)
      await page.evaluate(() => document.fonts.ready)
      const { q, r } = await Promise.race([
        held.promise,
        new Promise((_, reject) => setTimeout(() => reject(Error()), 4500).unref()),
      ])
      const config = await r.json()
      check(
        'FE5.delayed.first.' + (firstDevice ? 1 : 2),
        r.ok() &&
          q.url() === base + '/preferences' &&
          q.headers()['x-rc-device'] === deviceId &&
          historyPage.targetId === target.id &&
          historyPage.threadId === id &&
          !!historyPage.epoch &&
          !issued.length &&
          (await chat.locator('[data-message-key]').count()) > 0,
        '首屏消息已可见，原生账号偏好真实回复仍被暂扣，未提前请求阅读位置',
      )
      let crossed
      if (firstDevice) {
        await chat.evaluate(
          (el, { top, touch }) => {
            el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
            el.scrollTop = top
            el.dispatchEvent(new Event('scroll'))
          },
          { top: goal, touch: narrow },
        )
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.mark?.item === 'answer')
        crossed = await local()
        if (crossed.account !== null || crossed.pending || issued.length) throw Error()
      }
      const read = response('GET'),
        save = firstDevice ? response('PATCH') : undefined
      delivered.resolve()
      const receipt = await read
      const state = await receipt.json()
      const fields = new URL(receipt.url()).searchParams
      const valid = () =>
        issued.every((q) => q.url() === receipt.url() && q.headers()['x-rc-device'] === deviceId)
      const bound =
        receipt.ok() &&
        fields.get('archived') === 'false' &&
        fields.get('epoch') === historyPage.epoch &&
        !!fields.get('scope') &&
        fields.get('scope') === config.scope
      if (firstDevice) {
        const confirmed = await save
        const body = await confirmed.json()
        const change = confirmed.request().postDataJSON()
        await page.waitForFunction(() => history.state.codexRcReadingPositions[0].version === 1)
        const final = await local()
        scope = fields.get('scope')
        saved = change.mark
        check(
          'W12-229',
          bound &&
            valid() &&
            calls() === 'GET,PATCH' &&
            state.revision === 0 &&
            state.mark === null &&
            change.revision === 0 &&
            confirmed.ok() &&
            body.revision === 1 &&
            same(crossed.mark, saved) &&
            same(saved, body.mark) &&
            final.account === scope &&
            final.change === crossed.change &&
            !final.pending &&
            Number.isSafeInteger(final.revision),
          '账号偏好迟到时只在本页暂存滚动，真实作用域核实后为本次滚动绑定账号和配置修订，先读取再提交一次，服务确认。未注入旧匿名条目',
        )
      } else {
        await page.waitForFunction(
          (y) => Math.abs(document.querySelector('.chat .transcript').scrollTop - y) <= 3,
          goal,
        )
        const entry = await local()
        check(
          'W12-218',
          active.size === 2 &&
            bound &&
            valid() &&
            calls() === 'GET' &&
            fields.get('scope') === scope &&
            state.revision === 1 &&
            same(saved, state.mark) &&
            same(saved, entry.mark) &&
            entry.account === scope &&
            !entry.pending &&
            writes.every((v) => v === api + 'auth/login' || v === base + '/preferences'),
          '另一台设备同次打开已展示首屏，真实偏好就绪后只读同一账号的位置，按原修订定位到第一台设备所存锚点，误差最多三像素',
        )
      }
    },
    permit,
  )
}
await pair(async () => {
  await open(true)
  await open(false)
})
