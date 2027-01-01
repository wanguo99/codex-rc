import assert from 'node:assert/strict'
import { mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, closeSettings } from './status_controls_pair.mjs'

const s = {}
const errorLabel = ({ detail, requestId }) => detail + '（请求 ID：' + requestId + '）'
const active = (locator) => locator.evaluate((el) => el === document.activeElement)
const close = async () => assert.ok(await closeSettings(s, s.model, () => s.activate(s.upper)))
async function catalog(first = false) {
  const { page, path, settings, activate, model, upper, choice, effort, profile, fast, apply, applyPolicy } =
    s
  const urls = [path + '/models', path + '/permission-profiles']
  const loading = settings.getByText('读取原生配置…', { exact: true })
  const models = page.waitForResponse(urls[0])
  const profiles = page.waitForResponse(urls[1])
  const entry = await model.elementHandle()
  // Delay consumption of the real GET responses only. Keep each body, status
  // and request intact, including the terminal service error on the first open.
  if (first)
    await page.evaluate((urls) => {
      if (urls.some((url) => new URL(url).origin !== location.origin)) throw Error('unexpected catalog')
      const original = window.fetch
      const gates = urls.map(() => {
        let release
        const done = new Promise((r) => {
          release = r
        })
        return { done, release }
      })
      const state = (window.catalogGate = {
        received: [],
        released: [],
        one: () => gates[0].release(),
        finish() {
          window.fetch = original
          gates.forEach((g) => g.release())
        },
      })
      window.fetch = async (...args) => {
        const response = await original(...args)
        const i = urls.indexOf(response.url)
        if (i >= 0 && args[1]?.method === 'GET') {
          await response.clone().arrayBuffer()
          state.received.push(i)
          await gates[i].done
          state.released.push(i)
        }
        return response
      }
    }, urls)
  const [m, p] = await Promise.all([models, profiles, activate(model)])
  if (first) {
    try {
      await page.waitForFunction(() => window.catalogGate.received.length === 2)
      assert.deepEqual(await page.evaluate(() => window.catalogGate.received.slice().sort()), [0, 1])
      await loading.waitFor()
      assert.ok(await active(upper))
      await entry.evaluate((el) => el.focus())
      check(
        'W20-138',
        (await active(upper)) &&
          (await page.locator('main.chat').evaluate((el) => el.inert)) &&
          (await settings.getAttribute('aria-modal')) === 'true' &&
          !s.writesOnly().length,
        '顶部关闭按钮初始获焦，后台状态栏尝试获取焦点仍被隔离，未启动终端',
      )
      const disabled = async () =>
        (
          await Promise.all([choice, effort, profile, fast, apply, applyPolicy].map((c) => c.isDisabled()))
        ).every(Boolean) &&
        (await loading.isVisible()) &&
        (await upper.isEnabled())
      assert.ok(await disabled())
      await page.evaluate(() => window.catalogGate.one())
      await page.waitForFunction(() => window.catalogGate.released.join() === '0')
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
      )
      check(
        'W20-130',
        (await disabled()) && !(await settings.locator('.error').count()),
        '双目录 GET 同时在途，模型先响应后仍显示加载，选择、Fast 和应用全部禁用，可关闭',
      )
    } finally {
      await page.evaluate(() => window.catalogGate.finish())
    }
    await page.waitForFunction(() => window.catalogGate.released.join() === '0,1')
  }
  assert.ok(m.request().method() === 'GET' && p.request().method() === 'GET')
  await settings.waitFor()
  await loading.waitFor({ state: 'detached' })
  return [m, p, await m.json(), await p.json()]
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  const { settings, choice, profile, effort, apply, applyPolicy } = s
  const errors = settings.locator('p.error')
  const retired = async () =>
    (await choice.inputValue()) === 'retired' &&
    (await choice.locator('option:checked').isDisabled()) &&
    (await choice.locator('option:checked').textContent()).trim() === 'retired（目录未提供）' &&
    (await apply.isDisabled())
  const [bad, ok, failed, permissions] = await catalog(true)
  if (mode === 'rust') {
    check(
      'FE8.Rust.catalog.blocked',
      [bad, ok].every((r) => r.ok() && r.headers()['x-rc-stub'] === 'true') &&
        !failed.items.length &&
        !permissions.items.length &&
        (await choice.isDisabled()) &&
        (await effort.isDisabled()) &&
        (await profile.isDisabled()) &&
        (await apply.isDisabled()) &&
        (await applyPolicy.isDisabled()) &&
        !s.writesOnly().length,
      '原生目录均为占位，禁用选择和应用，不将空响应计为目录故障恢复',
    )
    await close()
    return
  }
  assert.ok(
    bad.status() === 409 &&
      failed.detail === '模型目录分页异常。' &&
      ok.ok() &&
      permissions.current === 'fixture-current',
  )
  assert.equal(await profile.inputValue(), 'fixture-current')
  await profile.selectOption('fixture-next')
  check(
    'W20-133',
    (await errors.count()) === 1 &&
      (await settings.getByRole('alert').textContent()) === errorLabel(failed) &&
      (await choice.isDisabled()) &&
      (await effort.isDisabled()) &&
      (await retired()) &&
      (await profile.isEnabled()) &&
      (await profile.inputValue()) === 'fixture-next' &&
      (await applyPolicy.isEnabled()),
    '模型分页冲突 409，模型、强度和应用不可用，权限仍可选且能启用独立应用入口',
  )
  await close()
  const [okModel, badProfile, models, rejected] = await catalog()
  assert.ok(okModel.ok() && badProfile.status() === 409 && rejected.detail === '权限模式目录分页异常。')
  check(
    'W20-144',
    !models.items.some((m) => m.model === 'retired') && (await choice.isEnabled()) && (await retired()),
    '完整模型目录缺少会话原模型，原值保留且标注目录未提供，不能选回失效项或直接提交',
  )
  const labels = await choice
    .locator('option:not(:disabled)')
    .evaluateAll((items) => items.map((item) => [item.value, item.label]))
  check(
    'W20-142',
    models.items.length === 3 &&
      !models.items[2].displayName &&
      JSON.stringify(labels) ===
        JSON.stringify([
          ['', '请选择模型'],
          ['demo', 'Current'],
          ['demo-next', 'Next'],
          ['limited', 'limited'],
        ]),
    '逐项核对目录 ID、显示名和缺失时回退到 ID',
  )
  await choice.selectOption('demo-next')
  check(
    'W20-134',
    (await errors.count()) === 1 &&
      (await settings.locator('p.error.small').textContent()) === errorLabel(rejected) &&
      (await profile.isDisabled()) &&
      (await applyPolicy.isDisabled()) &&
      (await choice.inputValue()) === 'demo-next' &&
      (await effort.isEnabled()) &&
      (await apply.isEnabled()),
    '权限分页冲突 409，错误仅在权限区，模型候选可选且能启用独立应用入口',
  )
  await close()
  const [a, b, restored, profiles] = await catalog()
  check(
    'FE8.catalog.recovered',
    a.ok() &&
      b.ok() &&
      restored.items.length === 3 &&
      profiles.current === 'fixture-current' &&
      (await profile.inputValue()) === 'fixture-current' &&
      (await profile.isEnabled()) &&
      (await choice.isEnabled()) &&
      (await retired()) &&
      !(await errors.count()) &&
      !s.writesOnly().length,
    '再次打开两份目录均可用且失效原模型不被预选替换，全程无设置写入',
  )
  await close()
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
