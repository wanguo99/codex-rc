// Fail only delivery of two real replies. Keep history.state, the device,
// account and target intact through the first real SSH epoch rotation.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { signal } from './plan_fixture.mjs'

const reader = readerAccess()
const params = (r) => new URL(r.url()).searchParams
const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'pages', 'width', 'block'].every((k) => a[k] === b[k]) &&
  ['fraction', 'offset'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(1, Math.abs(a[k]), Math.abs(b[k])),
  )
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const raw = await row.getAttribute('data-thread-id')
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const path = reader.select(base, raw)
  const reading = (q) => q.url().startsWith(path + '/reading?')
  const requests = []
  page.on('request', (q) => {
    if (reading(q)) requests.push(q)
  })
  const [first] = await Promise.all([page.waitForResponse(reading), activate(row.locator('.thread-row'))])
  const epoch = params(first).get('epoch'),
    account = params(first).get('scope')
  const panel = page.locator('.chat .transcript')
  const local = () => page.evaluate(() => history.state?.codexRcReadingPositions?.[0])
  const methods = () => requests.map((q) => q.method()).join()
  const legitimate = () =>
    requests.every(
      (q) =>
        q.headers()['x-rc-device'] === deviceId &&
        params(q).get('archived') === 'false' &&
        params(q).get('scope') &&
        params(q).get('epoch'),
    )
  const aligned = (top) =>
    page.waitForFunction(
      (y) => Math.abs(document.querySelector('.chat .transcript')?.scrollTop - y) <= 3,
      top,
    )
  await page.waitForFunction(
    () =>
      document.querySelector('.chat .transcript')?.scrollTop > 1500 &&
      history.state?.codexRcOpenSession?.account,
  )
  await page.waitForLoadState('networkidle')
  check(
    'FE5.epoch.initial',
    first.ok() &&
      epoch &&
      account &&
      Number.isSafeInteger(target.configRevision) &&
      (await first.json()).revision === 0 &&
      methods() === 'GET' &&
      legitimate(),
    '首个真实代次、目标配置修订、设备与非空账号均已确认，初始位置修订零',
  )
  async function interrupt(url, start, revision) {
    async function lose(method, top) {
      let actual
      await page.route(
        url,
        async (route) => {
          const q = route.request()
          if (
            q.method() !== method ||
            q.headers()['x-rc-device'] !== deviceId ||
            (method === 'PATCH' && !reader.permit(q))
          )
            return route.abort()
          const response = await route.fetch({ maxRedirects: 0 })
          if (response.ok()) actual = await response.json()
          await route.abort()
        },
        { times: 1 },
      )
      const [failure] = await Promise.all([
        page.waitForEvent('requestfailed', (q) => q.url() === url && q.method() === method),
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
      return { actual, request: failure }
    }
    const a = await lose('PATCH', start)
    const committed = a.request.postDataJSON()
    const b = await lose('GET', start + 420)
    const pending = await local()
    check(
      'FE5.epoch.pending.' + revision,
      committed.revision === revision &&
        a.actual.revision === revision + 1 &&
        b.actual.revision === revision + 1 &&
        same(a.actual.mark, committed.mark) &&
        same(b.actual.mark, committed.mark) &&
        pending.pending &&
        pending.version === null &&
        pending.account === params(b.request).get('scope') &&
        pending.epoch === params(b.request).get('epoch') &&
        pending.revision === target.configRevision &&
        !same(pending.mark, committed.mark) &&
        legitimate(),
      '原始写已提交，后续复核也已获真实修订。只丢弃这两次交付，使后一滚动留在原账号本页，待核修订为空',
    )
    return { pending, mark: committed.mark }
  }
  async function rotate(step) {
    // Delay the replacement tab's normal authenticated session read while
    // the private loopback controller reopens its own synthetic SSH binding.
    let complete = false
    await page.route(
      api + 'auth/session',
      async (route) => {
        if (route.request().url() !== api + 'auth/session' || route.request().method() !== 'GET')
          return route.abort()
        try {
          await signal(step)
          complete = true
        } finally {
          await route.continue()
        }
      },
      { times: 1 },
    )
    const [r] = await Promise.all([page.waitForResponse(api + 'targets'), page.reload()])
    const current = (await r.json()).items.find((t) => t.id === target.id)
    if (!complete || !current || current.connectionState !== 'online') throw Error()
    return current
  }
  const { pending } = await interrupt(first.url(), 250, 0)
  const resumed = page.waitForResponse((r) => reading(r) && r.request().method() === 'GET')
  const continued = page.waitForResponse((r) => reading(r) && r.request().method() === 'PATCH')
  resumed.catch(() => {})
  continued.catch(() => {})
  const changed = await rotate('same')
  const refreshed = await resumed
  const reread = await refreshed.json()
  const saved = await continued
  const latest = await saved.json()
  const data = saved.request().postDataJSON()
  const after = params(refreshed).get('epoch')
  await aligned(670)
  await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 2)
  const restored = await local()
  check(
    'W12-226',
    changed.configRevision === target.configRevision &&
      after &&
      after !== epoch &&
      params(refreshed).get('scope') === account &&
      refreshed.ok() &&
      reread.revision === 1 &&
      !same(reread.mark, pending.mark) &&
      saved.url() === refreshed.url() &&
      saved.ok() &&
      data.revision === 1 &&
      latest.revision === 2 &&
      same(data.mark, pending.mark) &&
      same(latest.mark, pending.mark) &&
      restored.epoch === after &&
      restored.change === pending.change &&
      !restored.pending &&
      same(restored.mark, pending.mark) &&
      legitimate() &&
      methods() === 'GET,PATCH,GET,GET,PATCH',
    '同账号、同配置的真实 SSH 新代次通过重载恢复。先按新代次复核服务修订，无额外滚动只续写一次较新的待存位置，原旧写未重发',
  )
  const previous = await interrupt(saved.url(), 410, 2)
  const updated = await rotate('changed')
  await row.waitFor()
  await page.waitForFunction(() => !history.state?.codexRcOpenSession)
  await page.waitForLoadState('networkidle')
  check(
    'FE5.epoch.closed',
    requests.length === 7 &&
      !(await panel.count()) &&
      updated.configRevision === target.configRevision + Number(!narrow),
    narrow
      ? '第三次认证的原生账号已变化，旧选择失效，未自动读取原位置'
      : '第三次认证前修改临时设备名称，配置修订已变，旧选择失效，未自动读取原位置',
  )
  const [fresh] = await Promise.all([page.waitForResponse(reading), activate(row.locator('.thread-row'))])
  const view = await fresh.json()
  const scope = params(fresh).get('scope'),
    last = params(fresh).get('epoch')
  await page.waitForFunction(
    () =>
      document.querySelector('.chat .transcript')?.clientHeight > 0 &&
      history.state?.codexRcOpenSession?.account,
  )
  await page.waitForLoadState('networkidle')
  const atEnd = await local()
  check(
    narrow ? 'W12-226.account' : 'W12-226.revision',
    last !== after &&
      last !== epoch &&
      fresh.ok() &&
      fresh.request().method() === 'GET' &&
      (narrow
        ? scope !== account && view.revision === 0 && view.mark === null
        : scope === account && view.revision === 3 && same(view.mark, previous.mark)) &&
      !same(view.mark, previous.pending.mark) &&
      !atEnd?.pending &&
      legitimate() &&
      methods() === 'GET,PATCH,GET,GET,PATCH,PATCH,GET,GET' &&
      !writes.some((u) => u.endsWith('/messages')),
    narrow
      ? '手动重新打开同号行只读新账号空书签，不提交旧账号的待存滚动'
      : '手动重开同号行仅读取已确认的修订三，配置改变阻止沿用旧代次待存滚动',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
