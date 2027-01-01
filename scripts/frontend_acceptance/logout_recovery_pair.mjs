// H021 and H027 run on an isolated disposable account. Dropped requests never
// reach the service. For a dropped reply, require the real service commit first.
import assert from 'node:assert/strict'
import { auth, origin, password, button, menu, login, fixture, pair, check } from './registry_fixture.mjs'

const logout = auth + 'logout'
const session = auth + 'session'
const key = 'codex-rc.logout.v1.central'
const locked = (page) => page.getByRole('heading', { name: '工作台已锁定' })
const retry = (page) => button(page, '重试退出')
const review = (page) => button(page, '核对登录状态')
const useCurrent = (page) => button(page, '继续使用当前身份')
const pending = (page) => page.evaluate((k) => JSON.parse(sessionStorage.getItem(k)), key)
const signOut = async (page) => {
  await menu(page).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
}
async function begin(page) {
  await page.goto(origin)
  const initial = await login(page, 'admin', password, (el) => el.click())
  const calls = []
  page.on('request', (r) => {
    if ([logout, session].includes(r.url())) calls.push(r.url())
  })
  return { calls, id: initial.deviceId }
}
async function undelivered(page) {
  const { calls, id } = await begin(page)
  await page.route(logout, (r) => r.abort(), { times: 1 })
  const [request, response] = await Promise.all([
    page.waitForRequest(logout),
    page.waitForResponse(session),
    signOut(page),
  ])
  await page.getByText('原设备仍已登录，请重试退出。').waitFor()
  const record = await pending(page)
  assert.ok(
    request.method() === 'POST' &&
      (await request.headerValue('x-rc-device')) === id &&
      record.mode === 'central' &&
      record.device === id &&
      response.ok() &&
      (await response.json()).deviceId === id &&
      calls.join() === [logout, session].join(),
  )
  return { calls, id }
}
async function active(page) {
  const { calls, id } = await undelivered(page)
  check(
    'W02-053',
    (await locked(page).isVisible()) &&
      (await retry(page).isEnabled()) &&
      (await review(page).isEnabled()) &&
      !(await page.locator('.workspace').count()),
    '浏览器拦下尚未到达服务的退出请求，自动只读核对发现原设备有效，提示仍登录，允许重试或核对',
  )
  calls.length = 0
  const [fresh] = await Promise.all([page.waitForResponse(session), page.reload()])
  await page.getByText('原设备仍已登录，请重试退出。').waitFor()
  check(
    'W02-039',
    fresh.ok() &&
      (await fresh.json()).deviceId === id &&
      (await pending(page)).device === id &&
      calls.join() === session &&
      !(await page.locator('.workspace').count()),
    '重载从本标签记录恢复锁定，只核对原设备一次，不重发退出',
  )
  const [lookup] = await Promise.all([page.waitForResponse(session), review(page).click()])
  await page.getByRole('button', { name: '核对登录状态', disabled: false }).waitFor()
  check(
    'W02-042',
    lookup.ok() &&
      (await lookup.json()).deviceId === id &&
      calls.join() === [session, session].join() &&
      (await locked(page).isVisible()),
    '手动核对只追加一次 H027，原设备仍有效时不发送 H021',
  )
  const [res, anonymous] = await Promise.all([
    page.waitForResponse(logout),
    page.waitForResponse(session),
    retry(page).click(),
  ])
  await button(page, '登录').waitFor()
  check(
    'W02-043',
    res.ok() &&
      !(await res.json()).authenticated &&
      (await res.request().headerValue('x-rc-device')) === id &&
      !(await anonymous.json()).authenticated &&
      calls.join() === [session, session, logout, session].join() &&
      !(await pending(page)) &&
      !(await locked(page).count()),
    '明确重试才对原设备提交一次真实退出，随后核验匿名并解除锁定',
  )
}
async function lost(page) {
  const { calls, id } = await begin(page)
  let committed = false
  await page.route(
    logout,
    async (route) => {
      const req = route.request()
      try {
        if (req.method() === 'POST' && (await req.headerValue('x-rc-device')) === id) {
          const response = await route.fetch({ maxRedirects: 0, maxRetries: 0, timeout: 7000 })
          committed = response.ok() && (await response.json()).authenticated === false
          await response.dispose()
        }
      } catch {
        committed = false
      } finally {
        await route.abort()
      }
    },
    { times: 1 },
  )
  await page.route(session, (r) => r.abort(), { times: 1 })
  await signOut(page)
  await page.getByText('退出结果未确认，请恢复连接后核对。').waitFor()
  check(
    'W02-052.transport',
    committed &&
      calls.join() === [logout, session].join() &&
      (await pending(page)).device === id &&
      (await locked(page).isVisible()) &&
      (await retry(page).isEnabled()) &&
      (await review(page).isEnabled()),
    '真实退出已生效，浏览器丢弃回包并阻断第一次核对。只读尝试一次后保留锁定与两个按钮。限传输失败分支',
  )
  await page.evaluate(() => {
    const channel = new BroadcastChannel('codex-rc.login')
    channel.onmessage = (e) => {
      if (e.data === 'check') window.receivedLogoutHint = true
      channel.close()
    }
  })
  const replies = []
  page.on('response', (r) => {
    if (r.url() === session) replies.push(r)
  })
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await button(page, '登录').waitFor()
  check(
    'W02-041',
    calls.join() === [logout, session, session, session].join() &&
      replies.length === 2 &&
      replies[0].ok() &&
      !(await replies[0].json()).authenticated &&
      !(await pending(page)),
    '受控联网事件触发只读核对，匿名结果清理退出记录，未重发退出',
  )
  await page.waitForFunction(() => window.receivedLogoutHint)
  check(
    'W02-055',
    replies[1].ok() &&
      !(await replies[1].json()).authenticated &&
      !(await locked(page).count()) &&
      !(await page.locator('.workspace').count()),
    '解除锁定后收到登录变更提示，正常登录页再次读取匿名身份',
  )
}
async function replace(page, writes) {
  const { calls, id } = await undelivered(page)
  const peer = await page.context().newPage()
  await peer.goto(origin)
  await signOut(peer)
  await button(peer, '登录').waitFor()
  const other = await login(peer, 'admin', password, (el) => el.click())
  assert.ok(other.deviceId && other.deviceId !== id)
  await peer.close()
  await page.bringToFront()
  calls.length = 0
  const [read] = await Promise.all([page.waitForResponse(session), review(page).click()])
  await useCurrent(page).waitFor()
  check(
    'W02-054',
    read.ok() &&
      (await read.json()).deviceId === other.deviceId &&
      calls.join() === session &&
      (await pending(page)).device === id &&
      !(await retry(page).count()) &&
      !(await review(page).count()) &&
      (await page.getByText('浏览器已切换登录身份，无法核对原设备。').isVisible()),
    '另一标签真实退出并重新登录，旧锁核对到新设备，只允许切换到当前身份',
  )
  const [fresh] = await Promise.all([page.waitForResponse(session), useCurrent(page).click()])
  await page.locator('.workspace').waitFor()
  check(
    'W02-044',
    fresh.ok() &&
      (await fresh.json()).deviceId === other.deviceId &&
      (await page.evaluate(() => history.state.rcDevice)) === other.deviceId &&
      !(await pending(page)) &&
      calls.join() === [session, session].join() &&
      writes.filter((u) => u === logout).length === 1,
    '明确继续才清除旧锁，按当前设备重新读取身份，未对新设备误发退出',
  )
}
async function noStorage(page) {
  const { calls, id } = await begin(page)
  await page.evaluate((k) => {
    const seen = new MutationObserver(() => {
      const locked = document.querySelector('.login-shell')
      if (!locked || !window.skippedLogoutStore) return
      const buttons = locked.querySelectorAll('button')
      if (
        buttons.length === 2 &&
        [...buttons].every((button) => button.disabled) &&
        !document.querySelector('.workspace') &&
        !sessionStorage.getItem(k)
      ) {
        window.inPageLock = true
        seen.disconnect()
      }
    })
    seen.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['disabled'],
    })
    const save = Storage.prototype.setItem
    Storage.prototype.setItem = function (key, value) {
      if (this === sessionStorage && key === k) {
        window.skippedLogoutStore = true
        throw new Error('storage unavailable')
      }
      return save.call(this, key, value)
    }
  }, key)
  const [response] = await Promise.all([page.waitForResponse(logout), signOut(page)])
  check(
    'W02-050',
    (await page.evaluate(() => window.inPageLock)) &&
      (await response.request().headerValue('x-rc-device')) === id,
    '本标签写锁失败且真实退出在途时，页内仍锁定，工作台撤下，退出绑定原设备且两按钮都禁用',
  )
  await button(page, '登录').waitFor()
  check(
    'W02-050.confirmed',
    response.ok() &&
      !(await response.json()).authenticated &&
      calls.join() === [logout, session].join() &&
      !(await locked(page).count()),
    '记录无法保存仍可完成真实退出，重新读取身份后显示登录页',
  )
}
await pair(async () => {
  for (const run of [active, lost, replace, noStorage]) await fixture(false, run)
})
