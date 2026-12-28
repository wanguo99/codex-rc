// Only the selected public JavaScript chunk may be lost. The synthetic message
// stays in the composer. Forbid sends, target changes and notification writes.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  mode,
  button,
  login,
  password,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const appearance = api + 'appearance'
const notices = api + 'notifications'
const targets = api + 'targets'
const dialogue = (page, name) => page.getByRole('dialog', { name, exact: true })
const version = (page) => page.locator('.tool-rail').getByRole('button', { name: /^Codex RC v/ })
const tutorial = (page) => button(page.locator('.tool-rail'), '使用教程')
const idle = (page) =>
  page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )
const request = (page, method) =>
  page.waitForResponse((r) => r.url() === appearance && r.request().method() === method)
const asset = (url, stem) =>
  new URL(url).origin === origin &&
  new RegExp('^/assets/' + stem + '-[^/]+\\.js$').test(new URL(url).pathname)
async function begin(page, stem) {
  const resources = []
  let nav = 0,
    device = 0
  page.on('request', (r) => {
    if (r.isNavigationRequest() && r.frame() === page.mainFrame()) nav++
    if (asset(r.url(), stem)) resources.push(r)
    if (r.url() === notices) device++
  })
  const list = page.waitForResponse(targets)
  await page.goto(origin)
  const actor = await login(page, 'admin', password, (el) => el.click())
  const [target] = (await (await list).json()).items
  assert.ok(target.manageable && target.connectionState === 'online')
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  await button(page.locator('.tool-rail'), '固定侧栏').click()
  assert.equal(resources.length, 0)
  const quiet = async () =>
    nav === 1 &&
    !device &&
    !(await page.locator('[data-codex-startup]').count()) &&
    (await page.evaluate(() => !sessionStorage.getItem('codex-rc.startup-retry')))
  return {
    actor,
    row,
    base: targets + '/' + encodeURIComponent(target.id),
    quiet,
    requests: () => resources.length,
  }
}
async function unavailable(page, stem, open) {
  const blocked = []
  await page.evaluate(() => {
    window.addEventListener('vite:preloadError', () => (window.chunkFailed = true), { once: true })
  })
  const route = (path) => asset(path.href, stem)
  await page.route(route, (r) => {
    blocked.push(r.request().url())
    return r.abort()
  })
  const missed = page.waitForEvent('requestfailed', (r) => asset(r.url(), stem))
  await open()
  await missed
  await page.waitForFunction(() => window.chunkFailed)
  await idle(page)
  assert.equal(new Set(blocked).size, 1)
  return blocked.length
}
async function separate(page, writes) {
  const { quiet, requests } = await begin(page, 'TutorialPanel')
  await button(page, '系统设置').click()
  await button(dialogue(page, '系统设置'), '关闭设置').click()
  await version(page).click()
  await button(dialogue(page, '版本信息'), '关闭版本信息').click()
  const before = requests()
  const [assetReply] = await Promise.all([
    page.waitForResponse((r) => asset(r.url(), 'TutorialPanel')),
    tutorial(page).click(),
  ])
  await button(dialogue(page, '使用教程'), '关闭使用教程').waitFor()
  check(
    'W24-735',
    !before && requests() === 1 && assetReply.ok() && (await quiet()) && writes.join() === auth + 'login',
    '真实设置及版本信息均完成打开与关闭，首次点击教程才请求一次独立脚本并显示教程面板',
  )
}
async function draft(page, writes, reader, isVersion) {
  const name = isVersion ? '版本信息' : '使用教程'
  const stem = isVersion ? 'SettingsDialog' : 'TutorialPanel'
  const { quiet, requests, base, row } = await begin(page, stem)
  reader.select(base, await row.getAttribute('data-thread-id'))
  await row.locator('.thread-row').click()
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const value = '未发送的合成草稿'
  await editor.fill(value)
  const failures = await unavailable(page, stem, () => (isVersion ? version(page) : tutorial(page)).click())
  check(
    isVersion ? 'W24-737' : 'W24-738',
    requests() === failures &&
      !(await dialogue(page, name).count()) &&
      (await editor.inputValue()) === value &&
      (await quiet()) &&
      writes.every((v) => v === auth + 'login' || v.startsWith(base + '/')),
    '只在浏览器阻断' + name + '首次脚本请求，未显示面板，编辑区保留原草稿，没有首屏重试、消息写入或切换会话',
  )
}
async function notify(page, writes, expect) {
  const { actor, quiet, requests } = await begin(page, 'NotificationPanel')
  const panel = dialogue(page, '系统设置')
  const [initial] = await Promise.all([request(page, 'GET'), button(page, '系统设置').click()])
  const before = await initial.json()
  const failures = await unavailable(page, 'NotificationPanel', () =>
    panel.getByRole('tab', { name: '通知', exact: true }).click(),
  )
  const follow = panel.getByRole('switch', { name: '系统推送跟随交互弹窗范围', exact: true })
  const value = !(await follow.isChecked())
  await follow.click()
  assert.equal(await follow.isChecked(), value)
  expect(value, before.revision)
  const reread = mode === 'rust' ? request(page, 'GET') : null
  const [reply] = await Promise.all([request(page, 'PUT'), button(panel, '保存设置').click()])
  const confirmed = mode === 'python'
  await (
    confirmed
      ? panel.getByRole('status').filter({ hasText: '已保存' })
      : panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' })
  ).waitFor()
  const sent = reply.request()
  const actual = await (confirmed ? reply : await reread).json()
  if (!confirmed) assert.deepEqual(actual, before)
  check(
    'W24-739',
    requests() === failures &&
      !(await button(panel, '开启推送').count()) &&
      (await quiet()) &&
      (await sent.headerValue('x-rc-device')) === actor.deviceId &&
      sent.postDataJSON().settings.pushFollowsPopup === value &&
      writes.join() === [auth + 'login', appearance].join() &&
      (confirmed
        ? reply.ok() && actual.settings.pushFollowsPopup === value && actual.revision > before.revision
        : reply.status() === 422 && !(await panel.getByText('已保存', { exact: true }).count())),
    '阻断本机通知脚本，未读取或写入通知订阅，账号跟随选项仍能修改并提交。' +
      (confirmed
        ? '真实 H016 返回更新后的选项与修订号'
        : 'Rust 以 422 拒绝完整请求，H015 读回原设置，未显示保存成功'),
  )
}
await pair(async () => {
  await fixture(false, separate)
  for (const isVersion of [true, false]) {
    const access = readerAccess()
    await fixture(false, (page, writes) => draft(page, writes, access, isVersion), access.permit)
  }
  let allowed
  const permit = (r) => {
    if (!allowed || r.url() !== appearance || r.method() !== 'PUT') return false
    const body = r.postDataJSON()
    if (body.revision !== allowed.revision || body.settings.pushFollowsPopup !== allowed.value) return false
    allowed = null
    return true
  }
  await fixture(
    false,
    (page, writes) =>
      notify(page, writes, (value, revision) => {
        allowed = { value, revision }
      }),
    permit,
  )
})
