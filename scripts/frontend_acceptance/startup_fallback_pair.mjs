// Browser-only faults on disposable public pages. Do not replace successful
// deployment or identity responses, and never synthesize a signed-in user.
import { api, auth, origin, button, fixture, pair, check } from './registry_fixture.mjs'

const deployment = api + 'deployment'
const capability = auth + 'session?capabilities=browser-login'
const marker = 'codex-rc.startup-retry'
const startup = (page) => page.locator('[data-codex-startup]')
const status = (page, text) => startup(page).getByRole('status').filter({ hasText: text })
async function markerFailure(page, writes, entry) {
  const stem = entry ? 'index' : 'startApp'
  await page.addInitScript((key) => {
    const save = Storage.prototype.setItem
    Storage.prototype.setItem = function (name, value) {
      if (this === sessionStorage && name === key) {
        save.call(this, 'fixture.attempts', String(Number(this.getItem('fixture.attempts')) + 1))
        throw new Error('controlled marker failure')
      }
      return save.call(this, name, value)
    }
  }, marker)
  const attempts = []
  const requests = []
  page.on('request', (request) => {
    if (request.isNavigationRequest() && request.url() === origin + '/?case=' + stem)
      attempts.push(performance.now())
    if (request.url() === auth + 'session') requests.push(request.method())
  })
  await page.route(
    (url) =>
      url.origin === origin &&
      url.pathname.startsWith('/assets/' + stem + '-') &&
      url.pathname.endsWith('.js'),
    (r) => (attempts.length <= 2 ? r.abort() : r.fallback()),
  )
  await page.goto(origin + '/?case=' + stem, { waitUntil: 'commit' })
  await button(page, '登录').waitFor({ timeout: 15000 })
  const saved = await page.evaluate(
    (key) => [sessionStorage.getItem(key), sessionStorage.getItem('fixture.attempts')],
    marker,
  )
  check(
    entry ? 'W01-028' : 'W01-029',
    attempts.length === 3 &&
      attempts[1] - attempts[0] >= 1400 &&
      attempts[2] - attempts[1] >= 1400 &&
      saved[0] === null &&
      saved[1] === '2' &&
      requests.join() === 'GET' &&
      writes.length === 0 &&
      page.url() === origin + '/login?case=' + stem,
    (entry ? '入口脚本' : '启动分包') +
      '连续两次浏览器阻断且重试标记只读，仍两次自动重载，第三次放行才读取匿名身份。持续故障可能反复重载',
  )
}
function instrument({ deployment, capability }) {
  const probe = (window.publicProbe = { rounds: [] })
  const schedule = window.setTimeout
  const clear = window.clearTimeout
  let timer
  window.setTimeout = function (task, delay, ...args) {
    const id = schedule.call(window, task, delay, ...args)
    if (delay === 12000) timer = id
    const previous = probe.rounds.at(-1)
    if (previous?.cancelled && !previous.backoff && [500, 1000, 2000, 4000, 5000].includes(delay))
      previous.backoff = delay
    return id
  }
  window.clearTimeout = function (id) {
    const current = probe.rounds.at(-1)
    if (current && current.timer === id) current.cleared = true
    clear.call(window, id)
  }
  const send = window.fetch
  window.fetch = async function (url, options) {
    const address = new URL(url, location.href).href
    if (address !== deployment && address !== capability) return send.call(window, url, options)
    const signal = options.signal
    let round = probe.rounds.find((r) => r.signal === signal)
    if (!round) {
      round = { signal, timer, start: performance.now(), n: probe.rounds.length + 1 }
      round.capability = new Promise((resolve) => {
        round.received = resolve
      })
      probe.rounds.push(round)
      signal.addEventListener(
        'abort',
        () => {
          round.cancelled = performance.now()
        },
        { once: true },
      )
    }
    const result = await send.call(window, url, options)
    if (address === capability) {
      const value = await result.clone().json()
      round.anonymous = result.ok && value.authenticated === false && value.sharedLogin === true
      round.received()
      return result
    }
    await round.capability
    round.valid = result.ok && (await result.clone().json()).apiVersion === 2
    if (round.n === 1) {
      await new Promise((resolve) => {
        probe.release = resolve
      })
      // One deliberately invalid MIME type only in this browser.
      return new Response(await result.text(), { headers: { 'content-type': 'text/plain' } })
    }
    if (round.n === 2) {
      await new Promise((resolve) => signal.addEventListener('abort', resolve, { once: true }))
      throw signal.reason
    }
    if (round.n < 6) throw new TypeError('simulated lost reply')
    return result
  }
}
async function probeFailures(page, writes) {
  let sessions = 0
  page.on('request', (r) => {
    if (r.url() === auth + 'session') sessions++
  })
  await page.addInitScript(instrument, { deployment, capability })
  await page.goto(origin, { waitUntil: 'commit' })
  await page.waitForFunction(() => typeof window.publicProbe?.release === 'function')
  const link = startup(page).getByRole('link', { name: '重新加载' })
  await link.focus()
  await link.evaluate((element) => {
    window.publicProbe.link = element
    window.publicProbe.release()
  })
  const focused = () => page.evaluate(() => document.activeElement === window.publicProbe.link)
  await status(page, '无法识别部署').waitFor()
  check(
    'W01-022',
    (await focused()) && !sessions && !(await button(page, '登录').count()),
    '仅在浏览器将首次真实 H028 的媒体类型改为非 JSON，显示版本提示，停留在未挂载的公共页面',
  )
  await status(page, '正在自动重连').waitFor({ timeout: 20000 })
  check(
    'W01-030',
    (await focused()) && (await link.isVisible()) && !sessions && !writes.length,
    '从部署不兼容改为自动重连时，原重载链接保持可见且仍持有焦点',
  )
  await button(page, '登录').waitFor({ timeout: 22000 })
  const rounds = await page.evaluate(() =>
    window.publicProbe.rounds.map(({ start, cancelled, valid, anonymous, cleared, backoff }) => ({
      start,
      cancelled,
      valid,
      anonymous,
      cleared,
      backoff,
    })),
  )
  const timeout = rounds[1]
  check(
    'W01-020',
    rounds.length === 6 &&
      rounds.every((r) => r.valid && r.anonymous && r.cleared && r.cancelled) &&
      timeout.cancelled - timeout.start >= 11900,
    '受控暂缓第二轮 H028，实时时钟到达 12 秒后中止。每轮两项真实探测共用一个信号，结束后均清理计时器',
  )
  check(
    'W01-021',
    [500, 1000, 2000, 4000, 5000].every(
      (delay, i) => rounds[i].backoff === delay && rounds[i + 1].start - rounds[i].cancelled >= delay - 30,
    ) &&
      sessions === 1 &&
      !writes.length,
    '服务响应在浏览器受控丢失后，按 0.5、1、2、4、5 秒退避，恢复成功才读取一次实际登录状态',
  )
}
await pair(async () => {
  for (const entry of [true, false])
    await fixture(false, (page, writes) => markerFailure(page, writes, entry))
  await fixture(false, probeFailures)
})
