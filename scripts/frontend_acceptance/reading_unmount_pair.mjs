// Full browser Vue teardown is invoked only on this disposable app. No page
// reload, visibility event, user logout or artificial clock advances the timer.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

let device, mark, account
function same(a, b) {
  const keys = 'block,fraction,item,offset,pages,turn,width'
  return (
    a &&
    b &&
    Object.keys(a).sort().join() === keys &&
    Object.keys(b).sort().join() === keys &&
    Object.keys(a).every((k) =>
      ['fraction', 'offset'].includes(k)
        ? Math.abs(a[k] - b[k]) <= Math.max(1, Math.abs(b[k])) * Number.EPSILON
        : a[k] === b[k],
    )
  )
}
async function run(write) {
  const access = readerAccess()
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const initial = page.waitForResponse(api + 'targets')
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      const t = (await (await initial).json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      const id = await row.getAttribute('data-thread-id')
      const base = access.select(api + 'targets/' + encodeURIComponent(t.id), id)
      const path = base + '/reading?',
        requests = []
      const bookmark = (q) => q.url().startsWith(path)
      page.on('request', (q) => {
        if (bookmark(q)) requests.push(q)
      })
      const [r] = await Promise.all([page.waitForResponse(bookmark), activate(row.locator('.thread-row'))])
      const state = await r.json(),
        scope = new URL(r.url()).searchParams.get('scope')
      const panel = page.locator('.chat .transcript')
      if (!write) {
        await page.waitForFunction(
          () => Math.abs(document.querySelector('.chat .transcript')?.scrollTop - 440) <= 3,
        )
        check(
          'FE5.unmount.persisted',
          r.ok() &&
            state.revision === 1 &&
            scope === account &&
            deviceId !== device &&
            same(state.mark, mark) &&
            requests.length === 1,
          '另一临时设备打开对齐的是卸载前已确认的首个位置，未覆盖为销毁时待存的第二个位置',
        )
        return
      }
      device = deviceId
      account = scope
      await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1000)
      await page.evaluate(() => document.fonts.ready)
      await page.waitForLoadState('networkidle')
      check(
        'FE5.unmount.start',
        r.ok() &&
          state.revision === 0 &&
          !state.mark &&
          !!scope &&
          requests.length === 1 &&
          (await page.evaluate(
            () => typeof document.querySelector('#app')?.__vue_app__?.unmount === 'function',
          )),
        '已核验作用域且原书签为空，Vue 实例可卸载，实际视口足够滚动',
      )
      const [saved] = await Promise.all([
        page.waitForResponse((r) => bookmark(r) && r.request().method() === 'PATCH'),
        panel.evaluate((el, touch) => {
          const transport = window.fetch.bind(window)
          const stats = (window.unmountedMark = { seen: 0, keepalive: false, hidden: false })
          for (const event of ['pagehide', 'visibilitychange'])
            window.addEventListener(event, () => (stats.hidden = true), { capture: true })
          window.fetch = (path, init) => {
            if (init?.method === 'PATCH' && String(path).includes('/reading?')) {
              stats.seen++
              stats.keepalive = init.keepalive === true
            }
            return transport(path, init)
          }
          el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -510 }))
          el.scrollTop = 440
          el.dispatchEvent(new Event('scroll'))
        }, narrow),
      ])
      const data = await saved.json(),
        req = saved.request(),
        body = req.postDataJSON()
      await page.waitForFunction(() =>
        history.state?.codexRcReadingPositions?.some((b) => b.version === 1 && !b.pending),
      )
      await panel.evaluate((el, touch) => {
        const stats = window.unmountedMark
        el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: 300 }))
        el.scrollTop = 760
        el.dispatchEvent(new Event('scroll'))
        stats.height = el.clientHeight
        stats.top = el.scrollTop
        stats.before = stats.seen
        document.querySelector('#app').__vue_app__.unmount()
        stats.after = stats.seen
      }, narrow)
      await new Promise((resolve) => setTimeout(resolve, 1200))
      const result = await page.evaluate(() => window.unmountedMark)
      mark = body.mark
      check(
        'FE5.unmount.disposed',
        result.top === 760 &&
          result.before === 1 &&
          result.after === 1 &&
          result.seen === 1 &&
          result.keepalive &&
          !result.hidden &&
          result.height > 0 &&
          !(await page.locator('.workspace').count()) &&
          saved.ok() &&
          req.headers()['x-rc-device'] === device &&
          req.url() === r.url() &&
          body.revision === 0 &&
          mark?.item === 'answer' &&
          data.revision === 1 &&
          same(data.mark, mark) &&
          requests.length === 2 &&
          writes.filter((u) => u === r.url()).length === 1,
        '首次合成滚动由有效设备以 keepalive 确认保存。再次滚动随即卸载整个应用，身份协调器先行销毁，即使等待超过一秒也没有第二次写入。不等同于仅卸载阅读器。',
      )
    },
    access.permit,
  )
}
await pair(async () => {
  await run(true)
  await run(false)
})
