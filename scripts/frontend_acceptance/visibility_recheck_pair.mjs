// Simulate visibility, cache restore and network loss only inside the browser.
// Do not inject credentials, fabricate successful service replies or issue a target operation.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  password,
  button,
  menu,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
const session = auth + 'session'
const targets = api + 'targets'
const visible = (page) => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
const workspace = (page) => page.locator('.workspace')
const empty = (page) => page.locator('.connections-empty')
const click = (el) => el.click()
async function pauseDelivery(page, url) {
  await page.evaluate((endpoint) => {
    const send = window.fetch
    window.fetch = async function (path, options) {
      if (new URL(path, location.href).href !== endpoint || options?.method !== 'GET')
        return send.call(window, path, options)
      window.fetch = send
      const reply = await send.call(window, path, options)
      await new Promise((resolve) => {
        window.releaseRead = () => {
          delete window.releaseRead
          resolve()
        }
      })
      return reply
    }
  }, url)
}
const held = (page) => page.waitForFunction(() => typeof window.releaseRead === 'function')
const release = (page) => page.evaluate(() => window.releaseRead())
const covered = (page) =>
  page.evaluate(() => {
    const app = document.querySelector('#app')
    return app.inert && getComputedStyle(app).visibility === 'hidden'
  })
async function gated(page, writes) {
  await page.goto(origin)
  await button(page, '登录').waitFor()
  await pauseDelivery(page, targets)
  const observed = []
  page.on('request', (r) => {
    if ([targets, session].includes(r.url())) observed.push(r.url())
  })
  const [actor, initial] = await Promise.all([
    login(page, 'admin', password, click),
    page.waitForResponse(targets),
  ])
  await held(page)
  const [same] = await Promise.all([page.waitForResponse(session), visible(page)])
  await workspace(page).waitFor()
  await release(page)
  await empty(page).waitFor()
  check(
    'W22-181',
    initial.ok() &&
      (await initial.request().headerValue('x-rc-device')) === actor.deviceId &&
      (await initial.json()).items.length === 0 &&
      same.ok() &&
      (await same.json()).deviceId === actor.deviceId &&
      observed.join() === [session, targets, session].join(),
    '真实目录响应交付前对同一设备作常规身份复核，原空目录结果继续生效，没有再取目录',
  )
  observed.length = 0
  await pauseDelivery(page, session)
  const [recheck] = await Promise.all([page.waitForResponse(session), visible(page)])
  await held(page)
  check(
    'W02-028.cover',
    (await covered(page)) && !(await workspace(page).isVisible()) && recheck.ok(),
    '模拟回前台，暂缓交付真实身份响应时页面不可交互且遮盖工作台',
  )
  await visible(page)
  await release(page)
  await workspace(page).waitFor()
  check(
    'W02-022.shared',
    observed.join() === session && (await recheck.json()).deviceId === actor.deviceId,
    '两次并发前台核验共享一次真实 H027，限共享分支，未触发单个等待者取消',
  )
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true })))
  assert.ok(await covered(page))
  await pauseDelivery(page, session)
  const [back] = await Promise.all([
    page.waitForResponse(session),
    page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))),
  ])
  await held(page)
  const hidden = await covered(page)
  await release(page)
  await workspace(page).waitFor()
  check(
    'W02-030',
    hidden &&
      back.ok() &&
      (await back.json()).deviceId === actor.deviceId &&
      !(await covered(page)) &&
      observed.join() === [session, session].join(),
    '受控持久化页面事件，历史返回时先复核身份再解除遮盖，未测试操作系统缓存驻留',
  )
  for (const automatic of [false, true]) {
    const denied = (r) => r.abort()
    await page.route(session, denied)
    const reconnect = button(page, '重新连接')
    try {
      await visible(page)
      await reconnect.waitFor({ timeout: 20000 })
      check(
        automatic ? 'W02-028.again' : 'W02-028',
        (await covered(page)) &&
          !(await workspace(page).isVisible()) &&
          (await page.getByRole('heading', { name: '暂时无法核验登录' }).isVisible()),
        '模拟回前台并阻断 H027 直至核验超时，保持私有界面不可见且显示重新连接入口',
      )
    } finally {
      await page.unroute(session, denied)
    }
    const [result] = await Promise.all([
      page.waitForResponse(session),
      automatic ? page.evaluate(() => window.dispatchEvent(new Event('online'))) : reconnect.click(),
    ])
    await workspace(page).waitFor()
    check(
      automatic ? 'W02-032' : 'W02-031',
      result.ok() &&
        (await result.json()).deviceId === actor.deviceId &&
        !(await covered(page)) &&
        !(await reconnect.count()) &&
        writes.join() === auth + 'login',
      (automatic ? '受控联网事件' : '点击重新连接') + '重新核验同一服务身份，恢复私有界面，无重复登录',
    )
  }
}
async function stale(page, writes, activate) {
  await page.goto(origin)
  const actor = await login(page, 'admin', password, activate)
  await empty(page).waitFor()
  await page.evaluate(
    (owner) =>
      history.replaceState(
        {
          ...history.state,
          keep: 'fixture',
          codexRcOpenSession: {
            owner,
            target: 'removed-device',
            threadId: 'synthetic-history',
            epoch: 'old',
            archived: false,
            fullscreen: true,
          },
        },
        '',
      ),
    JSON.stringify(['central', actor.deviceId, actor.user.id, actor.workspace.id]),
  )
  let reads = 0
  page.on('request', (r) => {
    if (r.url().startsWith(targets + '/')) reads++
  })
  const [result] = await Promise.all([page.waitForResponse(targets), page.reload()])
  await empty(page).waitFor()
  await page.waitForFunction(() => history.state?.codexRcOpenSession === null)
  check(
    'W07-081',
    result.ok() &&
      (await result.request().headerValue('x-rc-device')) === actor.deviceId &&
      (await result.json()).items.length === 0 &&
      (await page.evaluate(() => history.state.keep === 'fixture')) &&
      reads === 0 &&
      writes.join() === auth + 'login',
    '同一身份下人为保留已缺失目标的定位，真实空目录使页面回到列表并只清除此定位，没有探测历史、恢复或其他写入',
  )
}
async function revoked(page, writes, activate) {
  await page.goto(origin)
  await button(page, '登录').waitFor()
  await page.evaluate((endpoint) => {
    const send = window.fetch
    window.fetch = function (path, options) {
      if (new URL(path, location.href).href !== endpoint || options?.method !== 'GET')
        return send.call(window, path, options)
      window.fetch = send
      return send.call(window, path, { ...options, credentials: 'omit' })
    }
  }, targets)
  const seen = []
  page.on('response', (r) => {
    if ([targets, session].includes(r.url())) seen.push(r)
  })
  const actor = await login(page, 'admin', password, activate)
  await empty(page).waitFor()
  check(
    'W02-026',
    seen.map((r) => r.url()).join() === [session, targets, session, targets].join() &&
      seen[1].status() === 401 &&
      (await seen[2].json()).deviceId === actor.deviceId &&
      seen[3].ok() &&
      (await seen[3].request().headerValue('x-rc-device')) === actor.deviceId &&
      writes.join() === auth + 'login',
    '仅让首次目录 GET 不带 Cookie，真实 401 后以未变的设备重新核验身份，再读目录并恢复工作台',
  )
}
async function noChannel(page, writes, activate) {
  await page.context().addInitScript(() => {
    Object.defineProperty(window, 'BroadcastChannel', { value: undefined })
  })
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  await empty(page).waitFor()
  const peer = await page.context().newPage()
  await peer.goto(origin)
  await empty(peer).waitFor()
  await page.evaluate(() => {
    window.hints = []
    window.addEventListener('storage', (event) => {
      if (event.key === 'codex-rc.login')
        window.hints.push(
          !!event.newValue &&
            event.newValue !== event.oldValue &&
            /^[\da-f]{8}(-[\da-f]{4}){3}-[\da-f]{12}$/i.test(event.newValue),
        )
    })
  })
  await menu(peer).click()
  const [end, lookup] = await Promise.all([
    peer.waitForResponse(auth + 'logout'),
    page.waitForResponse(session),
    peer.getByRole('menuitem', { name: '退出登录' }).click(),
  ])
  await button(page, '登录').waitFor()
  await button(peer, '登录').waitFor()
  check(
    'W02-034',
    end.ok() &&
      lookup.ok() &&
      (await page.evaluate(() => window.hints.length > 0 && window.hints.every(Boolean))) &&
      !(await workspace(page).count()) &&
      writes.join() === [auth + 'login', auth + 'logout'].join(),
    '受控关闭广播通道，另一标签退出，真实 storage 随机信号触发接收页读取身份并撤下工作台',
  )
}
await pair(async () => {
  await fixture(false, gated)
  await fixture(false, revoked)
  await fixture(false, noChannel)
  for (const touch of [false, true]) await fixture(touch, stale)
})
