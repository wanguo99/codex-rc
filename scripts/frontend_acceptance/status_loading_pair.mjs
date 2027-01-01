import assert from 'node:assert/strict'
import { mode, narrow, origin, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, settings, closeSettings } from './status_controls_pair.mjs'

const s = {}
const current = (el) => el.evaluate((node) => node === document.activeElement && !node.closest('[inert]'))
const catalogs = () =>
  s.requests.filter((url) => url === s.path + '/models' || url === s.path + '/permission-profiles').length
const dialogs = () => [
  [s.model, s.settings, 'ModelPermissionsDialog', 'Tab', '模型与权限设置', 'W20-046', 'W20-048'],
  ...(mode === 'python'
    ? [[s.quota, s.view, 'QuotaDetailsDialog', 'Shift+Tab', '账户额度', 'W20-047', 'W20-049']]
    : []),
]

// Only a named JavaScript chunk served by this loopback fixture can be delayed.
// The page route precedes the fixture guard, so verify origin, asset and GET here.
function chunk(name) {
  const asset = new RegExp('^/assets/' + name + '-[a-zA-Z0-9_-]+\\.js$')
  return (url) => url.origin === origin && asset.test(url.pathname) && !url.search
}
async function late(trigger, view, name, next, code) {
  const { page } = s
  const reached = Promise.withResolvers()
  const wait = Promise.withResolvers()
  const pattern = chunk(name)
  await page.route(
    pattern,
    async (route) => {
      const request = route.request()
      if (request.method() !== 'GET' || !pattern(new URL(request.url()))) {
        reached.reject(Error('unexpected dialog route'))
        return route.abort()
      }
      reached.resolve(request)
      await wait.promise
      await route.continue()
    },
    { times: 1 },
  )
  let url
  try {
    const [request] = await Promise.all([
      page.waitForRequest((r) => pattern(new URL(r.url()))),
      trigger.press('Enter'),
    ])
    assert.equal(request, await reached.promise)
    assert.equal(request.method(), 'GET')
    url = request.url()
    await page.keyboard.press(next)
    assert.ok((await current(s.strength)) && !(await view.count()))
  } finally {
    wait.resolve()
  }
  await page.evaluate(async (url) => {
    if (new URL(url).origin !== location.origin) throw Error('unexpected asset')
    await import(url)
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
  }, url)
  check(
    code,
    (await current(s.strength)) && !(await view.count()) && !catalogs() && !s.writesOnly().length,
    '暂停实际脚本下载，键盘焦点已移至推理强度。放行并完成加载后未打开旧窗口或读取设置目录',
  )
}
async function failed(trigger, view, name, label, code) {
  const { page } = s
  const pattern = chunk(name)
  const rejected = []
  const reject = (route) => {
    rejected.push(route.request().method())
    return route.abort()
  }
  await page.route(pattern, reject)
  const before = catalogs()
  try {
    await trigger.press('Enter')
    await page.getByText(label + '加载失败，请刷新页面后重试。', { exact: true }).waitFor()
  } finally {
    await page.unroute(pattern, reject)
  }
  check(
    code,
    rejected.length > 0 &&
      rejected.every((method) => method === 'GET') &&
      (await current(trigger)) &&
      (await trigger.isEnabled()) &&
      !(await view.count()) &&
      catalogs() === before &&
      !s.writesOnly().length,
    '仅拒绝本地弹窗资源，提示刷新后重试，入口仍有焦点且可操作，没有打开半成品窗口或派发请求',
  )
}
// Keep both original responses pending in the page while the user closes the
// dialog. Observe real request signals, without fabricating replacement data.
async function abortCatalogs() {
  const { page, model, path, upper, settings: panel } = s
  await page.evaluate((path) => {
    const original = window.fetch
    const urls = [path + '/models', path + '/permission-profiles']
    if (urls.some((u) => new URL(u).origin !== location.origin)) throw Error('unexpected catalog')
    const signals = []
    let release
    const wait = new Promise((resolve) => {
      release = resolve
    })
    const state = { received: [], released: 0 }
    window.catalogGate = {
      state,
      canceled: () => signals.length === 2 && signals.every((signal) => signal.aborted),
      release() {
        window.fetch = original
        release()
      },
    }
    window.fetch = async (...args) => {
      const response = await original(...args)
      const i = urls.indexOf(response.url)
      if (i >= 0 && response.ok && args[1]?.method === 'GET') {
        await response.clone().arrayBuffer()
        signals.push(args[1].signal)
        state.received.push(i)
        await wait
        state.released++
      }
      return response
    }
  }, path)
  let returned
  try {
    await model.press('Enter')
    await page.waitForFunction(() => window.catalogGate.state.received.length === 2)
    await panel.getByText('读取原生配置…', { exact: true }).waitFor()
    returned = await closeSettings(s, model, () => upper.press('Enter'))
    await page.waitForFunction(() => window.catalogGate.canceled())
  } finally {
    await page.evaluate(() => window.catalogGate.release())
  }
  await page.waitForFunction(() => window.catalogGate.state.released === 2)
  const observed = await page.evaluate(() => window.catalogGate.state.received.sort().join())
  assert.ok(returned && observed === '0,1' && catalogs() === 2)
  await settings(s, model, 'Enter')
  check(
    'W20-137',
    catalogs() === 4 &&
      (await current(upper)) &&
      !s.writesOnly().length &&
      (await closeSettings(s, model, () => upper.press('Enter'))),
    '两份原始目录回执暂缓消费，关闭时两路实际 GET 信号均被取消，释放旧响应后重开只按新目录或占位状态显示',
  )
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  for (const [trigger, view, name, , label, code] of dialogs()) await failed(trigger, view, name, label, code)
  await page.reload()
  await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
  await s.strip.locator('.model-control:not(:disabled)').first().waitFor()
  if (mode === 'python') await s.quota.waitFor()
  for (const [trigger, view, name, next, , , code] of dialogs()) await late(trigger, view, name, next, code)
  await abortCatalogs()
  check(
    'FE8.loading.readonly',
    !s.writesOnly().length && catalogs() === 4,
    mode === 'python'
      ? '脚本延迟、取消和失败路径没有设置或命令写入'
      : 'Rust 无真实额度入口，跳过额度脚本，设置目录占位路径无写入',
  )
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
