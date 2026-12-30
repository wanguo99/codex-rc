import assert from 'node:assert/strict'
import { mode, narrow, origin, button, fixture, pair, check, escapeURL } from './registry_fixture.mjs'
import { attach, permit, settings, closeSettings } from './status_controls_pair.mjs'
const s = {}
const extra = {}
const python = mode === 'python'
const exact = (root, text) => root.getByText(text, { exact: true })
const row = (name) => s.page.locator('.thread-entry').filter({ has: exact(s.page, name) })
const catalogs = () =>
  s.requests.filter((url) => url.endsWith('/models') || url.endsWith('/permission-profiles'))
function guard(req) {
  if (permit(s, req) || permit(extra, req)) return true
  if (!extra.id || req.method() !== 'PATCH' || req.url() !== s.base + '/preferences') return false
  const { connectionEpoch, scope, revision, data } = req.postDataJSON()
  return (
    connectionEpoch === s.epoch &&
    !!scope &&
    Number.isSafeInteger(revision) &&
    Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
    !data.pins.length &&
    !data.manualOrder.length &&
    Object.keys(data.seen).length === 2 &&
    !!data.seen[s.id] &&
    !!data.seen[extra.id]
  )
}
async function switchTo(target) {
  const { page, activate } = s
  const name = target === s ? 'alpha current' : 'alpha history'
  const selected = row(name)
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url() === target.path + '/control' && r.ok()),
    activate(selected),
  ])
  const data = await resp.json()
  const expected = target === s ? 'demo' : 'demo-next'
  await s.strip.getByRole('button', { name: '模型与权限：' + expected, exact: true }).waitFor()
  assert.ok(data.epoch === s.epoch && data.thread.id === target.id && data.thread.model === expected)
}
async function filter(value) {
  const { page, base } = s
  const archived = value === 'archived'
  await page.getByRole('combobox', { name: '筛选类型', exact: true }).selectOption('status')
  const [reply] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().startsWith(base + '/threads?') &&
        new URL(r.url()).searchParams.get('archived') === String(archived),
    ),
    page.getByRole('combobox', { name: '筛选值', exact: true }).selectOption(value),
  ])
  if (archived) {
    await s.strip.waitFor({ state: 'detached' })
    assert.ok(
      python
        ? reply.ok() && !(await reply.json()).threads.length
        : reply.status() === 422 && reply.headers()['x-rc-stub'] === 'true',
    )
  } else {
    assert.ok(reply.ok())
    await switchTo(s)
  }
}
async function late(kind, archive) {
  const { page, activate, model, quota, view, upper } = s
  const isSettings = kind === 'ModelPermissionsDialog'
  const trigger = isSettings ? model : quota
  const panel = isSettings ? s.settings : view
  const target = isSettings && !archive ? extra : s
  const old = await trigger.elementHandle()
  const count = catalogs().length
  const file = new RegExp('^/assets/' + kind + '-[a-zA-Z0-9_-]+\\.js$')
  const allowed = (url) => url.origin === origin && file.test(url.pathname) && !url.search
  const arrived = Promise.withResolvers()
  const delayed = Promise.withResolvers()
  // The fixture guard is bypassed only for this exact public, same-origin GET.
  await page.route(
    new RegExp('^' + escapeURL(origin) + file.source.slice(1, -1) + '\\??(?:#.*)?$'),
    async (route) => {
      const request = route.request()
      if (request.method() !== 'GET' || !allowed(new URL(request.url()))) {
        arrived.reject(Error('unexpected asset'))
        return route.abort()
      }
      arrived.resolve(request.url())
      await delayed.promise
      await route.continue()
    },
    { times: 1 },
  )
  let url, delivered
  try {
    const [request] = await Promise.all([
      page.waitForRequest((r) => allowed(new URL(r.url()))),
      activate(trigger),
    ])
    url = await arrived.promise
    assert.ok(request.url() === url && !(await panel.count()))
    if (narrow) await activate(button(page, '返回会话列表'))
    if (archive) await filter('archived')
    else await switchTo(target)
    assert.ok(!(await old.evaluate((el) => el.isConnected)))
    delivered = page.waitForResponse(url)
  } finally {
    delayed.resolve()
  }
  const response = await delivered
  assert.ok(response.ok() && response.request().method() === 'GET' && !(await response.finished()))
  await page.evaluate(async (url) => {
    if (new URL(url).origin !== location.origin) throw Error('unexpected origin')
    await Promise.race([
      import(url),
      new Promise((_, reject) => setTimeout(() => reject(Error('asset load timeout')), 10000)),
    ])
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  }, url)
  assert.ok(!(await panel.count()) && catalogs().length === count)
  if (archive) await filter('all')
  const current = await trigger.elementHandle()
  assert.ok(await current.evaluate((el, old) => el !== old && el.isConnected && !old.isConnected, old))
  if (isSettings) {
    await settings({ ...s, ...target }, trigger)
    assert.deepEqual(catalogs().slice(count).sort(), [
      target.path + '/models',
      target.path + '/permission-profiles',
    ])
    assert.ok(await closeSettings(s, trigger, () => activate(upper)))
  } else {
    await activate(trigger)
    await view.waitFor()
    assert.ok(await exact(view, '配对额度').isVisible())
    await activate(button(view, '关闭额度详情'))
    await view.waitFor({ state: 'detached' })
    assert.ok(await trigger.evaluate((el) => document.activeElement === el))
  }
  return await current.evaluate((el, old) => el === document.activeElement && !old.isConnected, old)
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  extra.id = await row('alpha history').getAttribute('data-thread-id')
  extra.base = s.base
  extra.path = s.base + '/threads/' + encodeURIComponent(extra.id)
  assert.ok(extra.id && extra.id !== s.id)
  const first = await late('ModelPermissionsDialog', false)
  if (python)
    check(
      'W20-050',
      first && (await late('QuotaDetailsDialog', false)),
      '模型及额度的首个脚本仍在途中时切换真实会话，原按钮退场，旧脚本完成不打开旧窗口，主动重开仅使用新按钮和新范围',
    )
  else check('FE8.Rust.navigation.switch', first, '真实切换会话后只打开新会话的占位目录，缺少额度入口')
  await page.reload()
  await row('alpha current').waitFor({ state: 'attached' })
  if (!(await s.strip.isVisible())) await switchTo(s)
  await s.model.waitFor()
  const second = await late('ModelPermissionsDialog', true)
  if (python)
    check(
      'W20-051',
      second && (await late('QuotaDetailsDialog', true)) && catalogs().length === 4 && !s.writesOnly().length,
      '两种窗口各在首次加载中转到归档，旧按钮和状态条退场，回到非归档后仅显式重开的新范围面板恢复焦点',
    )
  else
    check(
      'FE8.Rust.navigation.archive',
      second && catalogs().length === 4 && !s.writesOnly().length,
      '归档目录实际拒绝，旧模型脚本完成无弹窗，主动回到可见会话才重新读取占位目录',
    )
}
await pair(() => fixture(narrow, run, guard))
