// Compare the same interaction on current and historical distributions.
// Interrupt only the unauthenticated identity read, then release one real GET.
import { auth, origin, button, fixture, pair, check } from './registry_fixture.mjs'
const session = auth + 'session'
const state = (page) =>
  page.evaluate(() => {
    const retry = [...document.querySelectorAll('button')].find(
      (b) => b.textContent.trim() === '重新读取登录状态',
    )
    const active = document.activeElement
    const focus =
      active === retry
        ? 'retry'
        : active === document.body
          ? 'body'
          : active?.id === 'login-name'
            ? 'name'
            : active?.tagName === 'A'
              ? 'link'
              : 'other'
    return {
      focus,
      retry: !retry
        ? 'absent'
        : retry.disabled
          ? 'disabled'
          : retry.getClientRects().length
            ? 'visible'
            : 'hidden',
      loading: !!document.querySelector('[data-codex-startup]')?.getClientRects().length,
      error: !!document.querySelector('.login-card [role=alert]')?.getClientRects().length,
      privateView: !!document.querySelector('.workspace'),
    }
  })
async function run(page, writes, activate) {
  const retry = button(page, '重新读取登录状态')
  const failed = (route) => route.abort()
  let reads = 0
  page.on('request', (r) => {
    if (r.url() === session && r.method() === 'GET') reads++
  })
  await page.route(session, failed)
  await page.goto(origin)
  await retry.waitFor({ timeout: 20000 })
  await page.unroute(session, failed)
  const n = reads
  const before = await state(page)
  await retry.focus()
  const start = await state(page)
  check(
    'W02-005.failure',
    n > 0 &&
      before.error &&
      !before.loading &&
      before.retry === 'visible' &&
      !before.privateView &&
      start.focus === 'retry',
    '浏览器拦截初次身份读取及退避重试 ' +
      n +
      ' 次，错误可见，重读按钮可用。初始焦点 ' +
      before.focus +
      '，点击前将焦点置于按钮',
  )
  // Hold the real response only at its browser consumer. Let the wire
  // request proceed with exactly the credentials chosen by the production app.
  await page.evaluate((endpoint) => {
    const original = window.fetch
    window.fetch = async function (resource, options) {
      if (new URL(resource, location.href).href !== endpoint || options?.method !== 'GET')
        return original.call(window, resource, options)
      window.fetch = original
      const reply = await original.call(window, resource, options)
      await new Promise((resolve) => {
        window.releaseIdentityRead = resolve
      })
      return reply
    }
  }, session)
  const [response] = await Promise.all([page.waitForResponse(session), activate(retry)])
  await page.waitForFunction(() => typeof window.releaseIdentityRead === 'function')
  try {
    const waiting = await state(page)
    check(
      'W02-005.wait',
      reads === n + 1 &&
        waiting.loading &&
        !waiting.error &&
        waiting.retry === 'absent' &&
        !waiting.privateView &&
        waiting.focus === 'body',
      '暂缓交付真实 H027 时启动页可见，错误和重读按钮已卸载，焦点 ' +
        waiting.focus +
        '，手动请求 ' +
        (reads - n) +
        ' 次',
    )
  } finally {
    await page.evaluate(() => window.releaseIdentityRead())
  }
  await page.locator('#login-name').waitFor()
  const after = await state(page)
  check(
    'W02-005',
    response.ok() &&
      !(await response.json()).authenticated &&
      reads === n + 1 &&
      !writes.length &&
      after.retry === 'absent' &&
      !after.loading &&
      !after.error &&
      !after.privateView &&
      after.focus === 'body',
    '放行后真实匿名响应，登录表单可见，错误与启动页移除，焦点 ' +
      after.focus +
      '，手动请求合计 ' +
      (reads - n) +
      ' 次，无写请求',
  )
}
await pair(async () => {
  for (const touch of [false, true]) await fixture(touch, run)
})
