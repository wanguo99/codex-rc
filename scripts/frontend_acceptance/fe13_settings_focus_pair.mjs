import assert from 'node:assert/strict'
import { api, check, fixture, mode, narrow, pair } from './registry_fixture.mjs'
import { attach, closeSettings, permit, settings } from './status_controls_pair.mjs'

const s = {}
const operations = []
let armed = false

function guard(req) {
  if (permit(s, req)) return true
  if (!armed || req.method() !== 'PATCH' || req.url() !== s.path + '/settings') return false
  const { operationId, ...fields } = req.postDataJSON()
  if (!operationId || operations.includes(operationId) || operations.length >= 2) return false
  if (
    Object.keys(fields).length !== 2 ||
    fields.connectionEpoch !== s.epoch ||
    fields.permissions !== 'fixture-next'
  )
    return false
  operations.push(operationId)
  armed = false
  return true
}

async function verify(response, expected) {
  assert.ok(response.ok())
  const receipt = await response.json()
  assert.deepEqual(
    [receipt.operationId, receipt.targetId, receipt.threadId, receipt.action, receipt.state],
    [operations.at(-1), s.base.split('/').at(-1), s.id, 'permissions', expected],
  )
}

async function apply(expected) {
  assert.ok(!armed && (await s.applyPolicy.isEnabled()))
  armed = true
  const [response] = await Promise.all([
    s.page.waitForResponse((r) => r.url() === s.path + '/settings' && r.request().method() === 'PATCH'),
    s.activate(s.applyPolicy),
  ])
  assert.ok(!armed)
  await verify(response, expected)
}

// Only delay delivery of real GETs after losing the second PATCH response. Let
// the confirmed receipt through first, keeping control unavailable until close.
function withhold({ path, base }) {
  const send = window.fetch
  const gate = (window.settingsProbe = { lost: false, held: false })
  const reads = new Promise((resolve) => {
    gate.confirm = resolve
  })
  const control = new Promise((resolve) => {
    gate.finish = () => {
      window.fetch = send
      gate.confirm()
      resolve()
    }
  })
  window.fetch = async (...args) => {
    const r = await send(...args)
    const method = args[1]?.method
    if (method === 'PATCH' && r.url === path + '/settings' && r.ok && !gate.lost) {
      const receipt = await r.clone().json()
      if (receipt.state === 'confirmed' && receipt.operationId) {
        gate.lookup = base + '/operations/' + encodeURIComponent(receipt.operationId)
        gate.lost = true
        throw new TypeError('synthetic lost settings receipt')
      }
    }
    if (gate.lost && method === 'GET') {
      if (r.url === path + '/control' && r.ok) {
        await r.clone().json()
        gate.held = true
        await control
      }
      if (r.url.startsWith(base + '/operations/') || r.url.startsWith(base + '/operations?')) {
        const receipt = await r.clone().json()
        if (r.url === gate.lookup && receipt.state === 'confirmed') gate.checked = true
        await reads
      }
    }
    return r
  }
}

async function run(page, writes, activate) {
  assert.equal(mode, 'python')
  await attach(s, page, writes, activate)
  const { model, upper, profile, applyPolicy, path, base } = s
  const entry = await model.elementHandle()
  await settings(s, model, 'Enter')
  await profile.selectOption('fixture-next')
  await apply('rejected')
  await s.settings.getByText('操作未执行。', { exact: true }).waitFor()
  await s.settings.locator('button.primary:not(:disabled)').filter({ hasText: '应用权限模式' }).waitFor()
  check(
    'W20-205',
    operations.length === 1 &&
      (await s.settings.isVisible()) &&
      (await profile.inputValue()) === 'fixture-next' &&
      (await s.settings.getByRole('alert').innerText()) === '操作未执行。' &&
      (await applyPolicy.isEnabled()),
    '服务端明确拒绝，仅一次人工写入。保留面板及权限选择，显示拒绝原因，原入口可再次应用',
  )
  await page.evaluate(withhold, { path, base })
  const start = s.requests.length
  try {
    const [read] = await Promise.all([
      page.waitForResponse(
        (r) =>
          operations.length === 2 &&
          r.request().method() === 'GET' &&
          r.url() === base + '/operations/' + encodeURIComponent(operations[1]),
      ),
      apply('confirmed'),
    ])
    await verify(read, 'confirmed')
    const retry = s.requests.slice(start)
    const write = retry.indexOf(path + '/settings')
    await s.settings.getByText('操作结果待核对，请勿重复提交。', { exact: true }).waitFor()
    check(
      'W20-209',
      operations.length === 2 &&
        [api + 'targets', path + '/control', base + '/operations'].every(
          (url) => retry.includes(url) && retry.indexOf(url) < write,
        ) &&
        !(await s.settings.getByText('操作未执行。', { exact: true }).count()),
      '再次人工应用时先复核目录、控制及操作记录，使用新操作号，旧错误已清除',
    )
    await page.waitForFunction(() => window.settingsProbe.held && window.settingsProbe.checked)
    check(
      'W20-206',
      (await s.settings.isVisible()) &&
        (await s.settings.getByRole('alert').innerText()) === '操作结果待核对，请勿重复提交。' &&
        (await profile.inputValue()) === 'fixture-next' &&
        (await applyPolicy.isDisabled()) &&
        s.writesOnly().length === 2,
      '服务端拒绝后仅手动重试一次。确认回执丢失，原操作号 GET 已返回确认，交付前仍提示待核对并禁用重复应用',
    )
    await page.evaluate(() => window.settingsProbe.confirm())
    await s.strip.locator('.permission-control[title="权限 fixture-next"]').waitFor({ state: 'attached' })
    await upper.evaluate((close, original) => {
      const panel = close.closest('[role="dialog"]')
      const gate = window.settingsProbe
      close.addEventListener(
        'keydown',
        (event) => {
          if (event.key === 'Enter' && close === document.activeElement) {
            gate.disabled = original.isConnected && original.disabled
          }
        },
        { once: true },
      )
      const observe = (event) => {
        if (!panel.contains(event.target) && event.target !== document.body) gate.escaped = true
      }
      document.addEventListener('focusin', observe, true)
      gate.stop = () => document.removeEventListener('focusin', observe, true)
    }, entry)
    const returned = await closeSettings(s, model, () => upper.press('Enter'))
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
    check(
      'W20-217.disabled',
      !returned &&
        (await entry.evaluate(
          (el) =>
            window.settingsProbe.disabled &&
            el.isConnected &&
            el.disabled &&
            !el.closest('[inert]') &&
            document.activeElement === document.body &&
            !window.settingsProbe.escaped,
        )),
      '确认后控制信息仍未交付，回车关闭时原入口实际禁用。窗口退出，背景解除 inert，焦点落在 body，未移到其他控件',
    )
    await s.quota.evaluate((quota) => {
      const gate = window.settingsProbe
      gate.stop()
      quota.addEventListener(
        'blur',
        () => {
          gate.blurred = true
        },
        { once: true },
      )
      quota.focus()
    })
    assert.ok(await s.quota.evaluate((el) => el === document.activeElement))
  } finally {
    await page.evaluate(() => window.settingsProbe.finish())
  }
  await s.strip.locator('.model-control:not(:disabled)').first().waitFor()
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
  check(
    'W20-217.preserve',
    (await entry.evaluate((el) => el.isConnected && !el.disabled)) &&
      (await s.quota.evaluate((el) => el === document.activeElement && !window.settingsProbe.blurred)),
    '用户把焦点移到额度按钮后再交付控制响应。原入口恢复可用，额度按钮全程保留焦点',
  )
  await settings(s, model, 'Enter', 'fixture-next')
  check(
    'W20-206.reopened',
    (await profile.inputValue()) === 'fixture-next' &&
      (await applyPolicy.isDisabled()) &&
      !(await s.settings.getByRole('alert').count()) &&
      s.writesOnly().length === 2,
    '入口重新可用后手动重开，模型及权限目录均为新的只读响应，当前模式与服务端一致，未保留错误、重复应用或重放',
  )
  await s.choice.selectOption('demo-next')
  check(
    'W20-217',
    (await entry.evaluate((el) => el.isConnected && !el.disabled)) &&
      (await closeSettings(s, model, () => upper.press('Enter'))) &&
      (await entry.evaluate((el) => el === document.activeElement)) &&
      !armed &&
      operations.length === 2 &&
      s.writesOnly().length === 2,
    '入口可用时回车关闭仍须回到原模型按钮。未应用的模型选择没有触发写入',
  )
}

await pair(() => fixture(narrow, run, guard))
