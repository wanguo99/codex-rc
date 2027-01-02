// Synthetic fragments never leave the browser. No ticket is submitted or
// redeemed. A single negative sign-in checks public theme after expiry.
import assert from 'node:assert/strict'
import {
  auth,
  origin,
  button,
  field,
  login,
  password,
  mode,
  secret,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const session = auth + 'session'
const signin = auth + 'login'
const available = mode === 'python'
const form = (page) => button(page, '登录')
const code = (page) => field(page, '一次性凭据')
const register = (page) => button(page, '创建账号')
async function visit(page, go) {
  const [reply] = await Promise.all([page.waitForResponse(session), go()])
  const identity = await reply.json()
  assert.ok(
    reply.ok() &&
      !identity.authenticated &&
      !!identity.publicRegistration === available &&
      !!identity.accountTickets === available,
  )
}
async function paths(page, writes, activate) {
  await visit(page, () => page.goto(origin))
  await form(page).waitFor()
  const link = page.getByRole('link', { name: '注册账号', exact: true })
  const path = available ? await link.getAttribute('href') : '/?register=1'
  assert.equal(path, '/?register=1')
  const child = await page.context().newPage()
  try {
    await visit(child, () => child.goto(origin + path))
    await (available ? register(child) : form(child)).waitFor()
    check(
      'W03-002' + (available ? '' : '.disabled'),
      (await form(page).isVisible()) &&
        !writes.length &&
        (available
          ? !new URL(child.url()).search && (await field(child, '用户名').inputValue()) === ''
          : !(await link.count()) &&
            !(await register(child).count()) &&
            new URL(child.url()).search === '?register=1'),
      available
        ? '使用真实注册链接开启独立标签，匿名重核后清除参数、显示空白注册表单，原标签仍为登录'
        : 'Rust 无注册链接，直接在新标签访问注册 URL 仍保留查询和登录页，无注册表单',
    )
  } finally {
    await child.close()
  }
  for (const bound of [true, false]) {
    const token = secret()
    const name = bound ? 'fixture-member' : ''
    const hash = new URLSearchParams({ account: 'invite', code: token, ...(bound ? { username: name } : {}) })
    const address = origin + '/?source=paired&register=1#' + hash
    await visit(page, () => page.goto(address))
    await (available ? code(page) : form(page)).waitFor()
    const current = new URL(page.url())
    const claim = field(page, '用户名')
    const result = available
      ? (await code(page).inputValue()) === token &&
        (await claim.inputValue()) === name &&
        (await claim.isEditable()) !== bound
      : !(await code(page).count()) &&
        !(await button(page, '设置密码').count()) &&
        !(await page.locator('#login-name').inputValue())
    check(
      (bound ? 'W03-006' : 'W03-007') + (available ? '' : '.disabled'),
      result && !current.hash && current.search === '?source=paired&register=1' && !writes.length,
      (bound ? '定向' : '开放') +
        '邀请使用合成片段，已清除片段并保留查询。' +
        (available
          ? bound
            ? '凭据预填、用户名只读'
            : '凭据预填、用户名保持空白且可编辑'
          : 'Rust 未开放邀请，登录页未带入邀请凭据或用户名'),
    )
    if (available && bound) {
      await activate(button(page, '返回登录'))
      await form(page).waitFor()
      await visit(page, () => page.reload())
      await register(page).waitFor()
      check(
        'W03-162',
        new URL(page.url()).search === '?source=paired' &&
          !(await code(page).count()) &&
          (await field(page, '用户名').inputValue()) === '' &&
          !writes.length,
        '退出邀请后重载，重新取得公开注册能力才消费触发参数，保留无关查询并清空此前的邀请信息',
      )
    }
  }
}
function failHistory() {
  const update = history.replaceState
  const state = (window.themeProbe = { blocked: 0 })
  history.replaceState = function (next, ...args) {
    if (history.state?.codexRcThemePreference === 'light' && !next?.codexRcThemePreference) {
      state.blocked++
      throw new DOMException('fixture history unavailable', 'SecurityError')
    }
    return update.call(history, next, ...args)
  }
  const send = window.fetch
  window.fetch = function (input, options) {
    if (String(input) === '/api/v2/deployment') state.initial = document.documentElement.dataset.theme
    return send.call(window, input, options)
  }
}
async function theme(page, writes, activate) {
  await page.goto(origin)
  const actor = await login(page, 'admin', password, activate)
  await page.locator('.connections-empty').waitFor()
  await page.evaluate(
    (device) =>
      history.replaceState({ ...history.state, rcDevice: device, codexRcThemePreference: 'light' }, ''),
    actor.deviceId,
  )
  await page.context().clearCookies()
  await page.addInitScript(failHistory)
  await visit(page, () => page.reload())
  await form(page).waitFor()
  const dark = () =>
    page.evaluate(
      () =>
        document.documentElement.dataset.theme === 'dark' &&
        document.querySelector('meta[name=color-scheme]').content === 'dark' &&
        document.querySelector('meta[name=theme-color]').content ===
          getComputedStyle(document.documentElement).getPropertyValue('--browser-chrome').trim(),
    )
  assert.ok(await dark())
  await page.locator('#login-name').fill('admin')
  await page.locator('#login-password').fill(secret())
  const [denied] = await Promise.all([page.waitForResponse(signin), activate(form(page))])
  await page.getByRole('alert').waitFor()
  const state = await page.evaluate(() => window.themeProbe)
  check(
    'W24-745',
    [401, 403].includes(denied.status()) &&
      state.initial === 'light' &&
      state.blocked > 0 &&
      (await dark()) &&
      !(await page.locator('.workspace').count()) &&
      writes.join() === [signin, signin].join(),
    '本页带合成历史浅色偏好先显示浅色，清除本标签临时 Cookie、阻断清理偏好的历史写入，真实 H020 拒绝后仍为公共深色且没有工作台',
  )
}
await pair(async () => {
  await fixture(false, paths)
  await fixture(false, theme)
})
