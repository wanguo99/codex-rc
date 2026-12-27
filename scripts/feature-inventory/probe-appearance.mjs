// Run as probe_appearance.py's child. Its private pipe carries synthetic PUT bodies for validation.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'
import { isDeepStrictEqual } from 'node:util'

const require = createRequire(new URL('../../frontend/package.json', import.meta.url))
const { chromium } = require('playwright')
const { url, password } = await json(stdin)
assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
const endpoint = url + '/api/v2/appearance'
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  let writes = 0
  let unexpectedWrite = false
  await page.route('**/*', (route) => {
    const request = route.request()
    const target = new URL(request.url())
    if (target.origin !== url) return route.abort()
    if (request.method() === 'PUT' && target.href === endpoint) writes++
    else if (
      request.method() !== 'GET' &&
      !(request.method() === 'POST' && target.pathname === '/api/v2/auth/login')
    ) {
      unexpectedWrite = true
      return route.abort()
    }
    return route.continue()
  })
  page.setDefaultTimeout(15000)
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const appearanceRead = () =>
    page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'GET')
  const [initial] = await Promise.all([appearanceRead(), page.locator('button[type=submit]').click()])
  assert.equal(initial.status(), 200)
  await initial.finished()
  const control = (root, role, name) => root.getByRole(role, { name, exact: true })
  const open = control(page, 'button', '系统设置')
  const panel = control(page, 'dialog', '系统设置')
  const button = (name) => control(panel, 'button', name)
  const tab = (name) => control(panel, 'tab', name)
  const alert = panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' })
  const saved = panel.getByRole('status').filter({ hasText: '已保存' })
  // Reopen through the application so the stock device-bound GET supplies the readback.
  const read = async () => {
    if (await panel.isVisible()) {
      await button('关闭设置').click()
      await panel.waitFor({ state: 'hidden' })
    }
    const [response] = await Promise.all([appearanceRead(), open.click()])
    assert.equal(response.status(), 200)
    await tab('外观').waitFor()
    assert.equal(await alert.count(), 0)
    return response.json()
  }
  await open.waitFor()
  let before = await read()
  assert.ok(isDeepStrictEqual(before, { revision: 0, settings: null }))
  const rows = []
  let baseline
  const check = (name, role = 'switch') => control(panel, role, name)
  const cases = [
    ['F21-008', '外观', control(panel, 'spinbutton', '正文宽度百分比'), 'chatWidth', 64],
    [
      'F21-009',
      '状态',
      check('模型', 'checkbox'),
      'statusFields',
      (fields) => fields.filter((x) => x !== 'model'),
    ],
    [
      'F21-010',
      '状态',
      button('下移推理强度'),
      'statusFields',
      (fields) => {
        const i = fields.indexOf('effort')
        assert.ok(i >= 0 && i + 1 < fields.length)
        return fields.toSpliced(i, 2, fields[i + 1], fields[i])
      },
    ],
    ['F21-011', '交互', check('完整渲染已加载消息（辅助阅读）', 'checkbox'), 'renderAllMessages', true],
    ['F22-022', '交互', panel.getByLabel('待处理交互', { exact: true }), 'autoInteractionPopup', false],
    ['F16-040', '交互', check('跨设备同步阅读进度'), 'syncReading', false],
    [
      'F22-027',
      '通知',
      check('任务完成', 'checkbox'),
      'notifications',
      (kinds) => kinds.filter((x) => x !== 'complete'),
    ],
    ['F22-028', '通知', check('系统推送跟随交互弹窗范围'), 'pushFollowsPopup', true],
    ['F20-036', '终端', check('系统粘贴前提示'), 'confirmSystemPaste', false],
    ['F20-036', '终端', check('粘贴后自动回车'), 'terminalPasteEnter', false],
    ['F21-001', '外观', panel.getByLabel('主题', { exact: true }), 'theme', 'light'],
  ]
  for (const [id, section, field, key, edit] of cases) {
    const available = await tab(section).isVisible()
    if (available) await tab(section).click()
    if (!available || !(await field.isVisible())) {
      assert.ok(['通知', '终端'].includes(section), id)
      rows.push({
        id,
        key,
        status: null,
        revision: null,
        skipped: available ? 'control-hidden' : 'tab-hidden',
      })
      continue
    }
    if (key === 'chatWidth') {
      assert.equal(await field.inputValue(), '90')
      await field.fill(String(edit))
    } else if (key === 'autoInteractionPopup') await field.selectOption({ label: '会话内' })
    else if (key === 'theme') await field.selectOption(edit)
    else await field.click()
    const count = writes
    const [reply] = await Promise.all([
      page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'PUT'),
      button('保存设置').click(),
    ])
    assert.equal(writes, count + 1, id)
    const body = reply.request().postDataJSON()
    assert.equal(body.revision, before.revision, id)
    // The first edit starts at the stock width. Every later PUT must differ only in its named preference.
    baseline ??= { ...body.settings, chatWidth: 90 }
    const value = typeof edit === 'function' ? edit(baseline[key]) : edit
    assert.ok(!isDeepStrictEqual(baseline[key], value), id)
    assert.ok(isDeepStrictEqual(body.settings, { ...baseline, [key]: value }), id)
    assert.ok([200, 422].includes(reply.status()), id)
    await (reply.ok() ? saved : alert).waitFor()
    assert.equal(await (reply.ok() ? alert : saved).count(), 0, id)
    const after = await read()
    if (reply.ok()) {
      assert.equal(after.revision, before.revision + 1, id)
      assert.ok(
        Object.keys(body.settings).every((field) =>
          isDeepStrictEqual(after.settings[field], body.settings[field]),
        ),
        id,
      )
      baseline = body.settings
    } else assert.ok(isDeepStrictEqual(after, before), id)
    rows.push({ id, key, status: reply.status(), revision: after.revision, body })
    before = after
  }
  assert.equal(writes, rows.filter((row) => row.body).length)
  assert.equal(unexpectedWrite, false)
  process.stdout.write(JSON.stringify(rows))
} finally {
  await browser.close()
}
