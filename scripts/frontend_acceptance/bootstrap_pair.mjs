// Transport losses are injected only in the local, disposable browser. All bytes,
// capability probes, sessions and successful replies come from the paired backend.
import assert from 'node:assert/strict'
import {
  api,
  button,
  check,
  fixture,
  origin,
  pair,
  password,
  recordFailureCounts,
} from './registry_fixture.mjs'

const key = 'codex-rc.startup-retry'
const asset = (stem) => (url) =>
  url.origin === origin && url.pathname.startsWith('/assets/' + stem + '-') && url.pathname.endsWith('.js')
const entry = asset('index'),
  app = asset('startApp'),
  workspace = asset('SessionWorkspace')
const waitLogin = (page) => page.locator('#login-name').waitFor()
const shell = (page) => page.locator('[data-codex-startup]')
const reload = (page) => shell(page).getByRole('link', { name: '重新加载', exact: true })
const marker = (page) => page.evaluate((k) => sessionStorage.getItem(k), key)
const message = (page, text) => shell(page).getByRole('status').filter({ hasText: text }).waitFor()
const reloadBy = async (page, action) => {
  await Promise.all([page.waitForEvent('framenavigated', (f) => f === page.mainFrame()), action()])
}

async function publicShell(page, writes, activate) {
  const address = origin + '/?keep=public'
  const failed = []
  const sessions = []
  page.on('request', (req) => {
    if (req.url() === api + 'auth/session') sessions.push(req.method())
  })
  await page.route(entry, (route) => {
    if (failed.length >= 2) return route.fallback()
    failed.push(performance.now())
    return route.abort('failed')
  })
  await page.goto(address)
  await message(page, '工作台入口加载失败，正在重试')
  check(
    'W01-006',
    await page.evaluate(
      () =>
        document.querySelector('meta[name=viewport]').content.includes('viewport-fit=cover') &&
        !!document.querySelector('link[rel=manifest]') &&
        !!document.querySelector('link[rel=apple-touch-icon]') &&
        !!document.querySelector('#document-palette') &&
        document.documentElement.dataset.theme === 'dark',
    ),
    '未挂载时保留安全区、应用清单、图标及内联深色调色板',
  )
  assert.equal(await marker(page), '1')
  await message(page, '工作台入口加载失败，请重新加载')
  check(
    'W01-007',
    failed.length === 2 && failed[1] - failed[0] >= 1400 && !sessions.length,
    '实际入口请求两次网络中断，初次重试标记已写，约 1.5 秒后自动再载',
  )
  check(
    'W01-008',
    (await marker(page)) === '1' &&
      (await reload(page).isVisible()) &&
      !(await page.locator('#login-name').count()),
    '已有标记时提供手动恢复，无私有身份读取',
  )
  await reloadBy(page, () => activate(reload(page)))
  await waitLogin(page)
  check(
    'W01-005',
    page.url() === origin + '/login?keep=public' && failed.length === 2 && sessions.join() === 'GET',
    '静态重载链接恢复同一地址的登录视图，保留查询串',
  )
  check('W01-012', (await marker(page)) === null, '成功挂载后本页重试标记已删除')
  await page.evaluate(() => {
    const script = document.querySelector('script[type=module]')
    script.dispatchEvent(new Event('error'))
  })
  check(
    'W01-031',
    (await marker(page)) === null && (await page.locator('#login-name').isVisible()),
    '登录挂载后合成迟到模块错误，标记没有重写，登录界面仍可用',
  )
  await page.addInitScript((k) => {
    const search = new URLSearchParams(location.search)
    if (search.get('storage') === 'denied') {
      const read = Storage.prototype.getItem
      Storage.prototype.getItem = function (name) {
        if (this === sessionStorage && name === k) throw new Error('simulated unavailable storage')
        return read.call(this, name)
      }
    }
  }, key)
  const deny = (route) => route.abort('failed')
  await page.route(entry, deny, { times: 1 })
  await page.goto(address + '&storage=denied')
  await message(page, '工作台入口加载失败，请重新加载')
  check(
    'W01-011',
    (await reload(page).isVisible()) && sessions.length === 1,
    '仅模拟无法读取会话存储，显示手动恢复，不进入自动重试',
  )
  assert.deepEqual(writes, [])
}

// A cold browser context is required because module preloads may reuse the
// already compiled login script, even after a full document navigation.
async function chunkRecovery(page, writes, activate) {
  const broken = origin + '/?keep=public&shell=removed'
  const chunks = []
  page.on('request', (req) => {
    if (req.isNavigationRequest() && req.url() === broken) chunks.push(performance.now())
  })
  await page.route(app, async (route) => {
    if (chunks.length > 2) return route.fallback()
    await page.evaluate(() => {
      const startup = document.querySelector('[data-codex-startup]')
      if (startup?.querySelector('[role=status]')?.textContent === '正在加载工作台…') startup.remove()
    })
    return route.abort('failed')
  })
  await page.goto(broken)
  await message(page, '工作台资源未加载，正在重试')
  check(
    'W01-010.first',
    chunks.length === 1 && (await marker(page)) === '1',
    '初次真实分包加载中断，应用启动层已写入重试标记',
  )
  assert.equal(await marker(page), '1')
  await message(page, '工作台资源未加载。')
  check(
    'W01-010',
    chunks.length === 2 && chunks[1] - chunks[0] >= 1400 && (await marker(page)) === '1',
    '真实 startApp 分包两次中断，沿用入口的一次性重试标记',
  )
  assert.equal(await shell(page).locator('strong').innerText(), 'Codex RC')
  await reloadBy(page, () => activate(reload(page)))
  await waitLogin(page)
  check(
    'W01-013',
    page.url() === origin + '/login?keep=public&shell=removed' && (await marker(page)) === null,
    '人为移除挂载前外壳，资源异常后重建品牌、状态和可点击重载链接',
  )
  assert.deepEqual(writes, [])
}

async function capabilities(page, writes, activate, touch) {
  const address = origin + '/?keep=boot'
  const deployment = api + 'deployment'
  const capability = api + 'auth/session?capabilities=browser-login'
  const probes = []
  const failed = { deploymentFailures: 0, capabilityFailures: 0, styleFailures: 0 }
  let sessions = 0,
    navigation = 0
  const privateLoads = new Set()
  page.on('request', (req) => {
    if (req.url() === api + 'auth/session') sessions++
    if (req.isNavigationRequest()) navigation++
    if (workspace(new URL(req.url()))) privateLoads.add(navigation)
  })
  page.on('requestfailed', (req) => {
    if (req.url() === deployment) failed.deploymentFailures++
    if (req.url() === capability) failed.capabilityFailures++
    if (req.resourceType() === 'stylesheet') failed.styleFailures++
  })
  page.on('response', (response) => {
    if (response.url() === deployment || response.url() === capability) probes.push(response)
  })
  await page.addInitScript((touch) => {
    window.workerCalls = 0
    if (touch) {
      delete Object.getPrototypeOf(navigator).serviceWorker
    } else {
      // Capability simulation only. The paired service still requires HTTPS.
      Object.defineProperty(window, 'isSecureContext', { value: false })
      Object.defineProperty(navigator, 'serviceWorker', {
        value: {
          register() {
            window.workerCalls++
            return Promise.resolve()
          },
        },
      })
    }
  }, touch)
  await page.goto(address)
  await waitLogin(page)
  const worker = await page.evaluate(() => ({
    calls: window.workerCalls,
    missing: !('serviceWorker' in navigator),
    insecure: !window.isSecureContext,
  }))
  const capabilitiesReceived = probes.filter((r) => r.url() === capability)
  const ready =
    worker.calls === 0 &&
    (touch ? worker.missing : worker.insecure) &&
    probes.length === 2 &&
    capabilitiesReceived.length === 1 &&
    probes.every((r) => r.ok()) &&
    sessions === 1
  if (!ready) {
    recordFailureCounts({
      ...failed,
      navigations: navigation,
      workerCounterMissing: Number(!Number.isSafeInteger(worker.calls)),
      currentDocumentRegistrations: Number.isSafeInteger(worker.calls) ? worker.calls : 0,
      missingWorker: Number(worker.missing),
      insecureContext: Number(worker.insecure),
      deploymentResponses: probes.length - capabilitiesReceived.length,
      capabilityResponses: capabilitiesReceived.length,
      unsuccessfulResponses: probes.filter((r) => !r.ok()).length,
      sessions,
      writes: writes.length,
      privateLoads: privateLoads.size,
    })
  }
  check(
    touch ? 'W24-349' : 'W24-348',
    ready,
    touch
      ? '模拟浏览器缺服务工作线程接口，真实部署和身份探测正常'
      : '仅在浏览器模拟非安全能力，不尝试注册，原 HTTPS 身份探测正常',
  )
  const sharing = await capabilitiesReceived[0].json()
  check(
    'W01-018',
    sharing.authenticated === false && sharing.sharedLogin === true,
    'H027 共享登录能力查询未带登录身份，返回允许共享登录',
  )
  const status = shell(page).getByRole('status')
  // A real identity read stays pending while the user explicitly reloads.
  let pending
  const hold = (route) => {
    pending = route
  }
  await page.route(api + 'auth/session', hold, { times: 1 })
  const wait = page.waitForRequest(api + 'auth/session')
  await page.reload()
  await wait
  await message(page, '正在加载工作台')
  check(
    'W01-023',
    (await status.isVisible()) && (await reload(page).isVisible()) && !privateLoads.size && sessions === 2,
    '身份确认期间保留公开状态和重载链接，未读取完整工作台',
  )
  await reloadBy(page, () => activate(reload(page)))
  await pending.abort('aborted').catch(() => {})
  await waitLogin(page)
  check(
    'W01-026',
    sessions === 3 && !privateLoads.size && page.url() === origin + '/login?keep=boot',
    '用户从未完成的身份核验重载，当前地址重新核验成功',
  )
  await page.locator('#login-name').fill('admin')
  await page.locator('#login-password').fill(password)
  const blockWorkspace = (route) => route.abort('failed')
  await page.route(workspace, blockWorkspace)
  const [auth] = await Promise.all([
    page.waitForResponse(api + 'auth/session'),
    activate(button(page, '登录')),
  ])
  assert.ok((await auth.json()).authenticated)
  await message(page, '工作台资源未加载，请重新加载。')
  check(
    'W01-025',
    privateLoads.size === 1 &&
      !(await page.locator('.workspace').count()) &&
      (await reload(page).isVisible()) &&
      page.url() === address,
    '真实登录后仅中断工作台分包，显示资源错误与手动重载，没有空白页或假工作台',
  )
  await page.unroute(workspace, blockWorkspace)
  const queued = []
  const heldNavigation = navigation + 1
  await page.route(workspace, (route) => {
    if (navigation !== heldNavigation) return route.fallback()
    queued.push(route)
  })
  const next = page.waitForRequest((req) => workspace(new URL(req.url())))
  await reload(page).focus()
  await reloadBy(page, () => page.keyboard.press('Enter'))
  await next
  await message(page, '正在加载工作台')
  check(
    'W01-024',
    privateLoads.size === 2 && !(await page.locator('.workspace').count()),
    '键盘恢复时重新核验登录，工作台分包未返回前保持占位',
  )
  await reloadBy(page, () => activate(reload(page)))
  for (const req of queued) await req.abort('aborted').catch(() => {})
  await page.locator('.workspace').waitFor()
  check(
    'W01-027',
    page.url() === address &&
      privateLoads.size === 3 &&
      !(await shell(page).count()) &&
      writes.length === 1 &&
      writes[0] === api + 'auth/login',
    '分包仍在途时再次重载，保留原地址和已验证会话，无登录重放或其它写入',
  )
}

await pair(async () => {
  await fixture(false, publicShell)
  await fixture(false, chunkRecovery)
  for (const touch of [false, true])
    await fixture(touch, (page, writes, activate) => capabilities(page, writes, activate, touch))
})
