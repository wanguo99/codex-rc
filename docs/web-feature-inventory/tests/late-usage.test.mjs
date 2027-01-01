import { assert, button, component, mount, patch, test } from './harness.mjs'
import { tick } from './workbench.mjs'

const setup = async (p, current = null) => {
  await p.evaluate(async (current) => {
    window.reads = []
    window.writes = []
    const model = (id) => ({
      model: id,
      defaultReasoningEffort: 'low',
      supportedReasoningEfforts: ['low', 'high'].map((reasoningEffort) => ({ reasoningEffort })),
      serviceTiers: [{ id: 'fast' }],
    })
    await window.mount(
      'ModelPermissionsDialog.vue',
      {
        thread: { id: 'sample', model: 'initial', reasoningEffort: 'low', permissionProfile: 'standard' },
        canChange: true,
        readModels: async () => {
          reads.push('models')
          return { available: true, items: [model('initial'), model('chosen'), model('elsewhere')] }
        },
        readProfiles: async () => {
          reads.push('profiles')
          return {
            current,
            items: ['standard', 'extended', 'other'].map((id) => ({
              id,
              allowed: true,
              description: '示例 ' + id,
            })),
          }
        },
        applySettings: async (command) => {
          writes.push(command)
        },
      },
      {},
      ['close'],
    )
  }, current)
  const select = (name) => p.getByRole('combobox', { name, exact: true })
  return {
    model: select('模型'),
    effort: select('推理强度'),
    profile: select('后续轮次权限模式'),
    fast: p.getByRole('switch', { name: 'Fast' }),
  }
}

test('权限目录未声明当前值时使用会话名称提示，与选择框的重复提交判定分开', async (t) => {
  const p = await component(t)
  const { profile } = await setup(p)
  const apply = button(p, '应用权限模式')
  await p.getByText('当前权限模式：standard', { exact: true }).waitFor()
  // CHECK late-usage-profile-fallback
  assert.equal(await profile.inputValue(), '')
  await profile.selectOption('standard')
  assert.ok(await apply.isEnabled())
  await patch(p, { thread: { id: 'sample', permissionProfile: 'extended' } })
  // CHECK late-usage-profile-change
  await p.getByText('当前权限模式：extended', { exact: true }).waitFor()
  assert.equal(await profile.inputValue(), 'standard')
  await apply.click()
  assert.deepEqual(await p.evaluate(() => writes), [{ kind: 'permissions', permissions: 'standard' }])
})

test('同一会话收到其他端模型或权限更新不覆盖本地选择，失去资格仍会禁止提交', async (t) => {
  const p = await component(t)
  const { model, effort, profile, fast } = await setup(p, 'standard')
  await model.selectOption('chosen')
  await effort.selectOption('high')
  await fast.click()
  await profile.selectOption('extended')
  const changes = {
    id: 'sample',
    model: 'elsewhere',
    reasoningEffort: 'low',
    serviceTier: null,
    permissionProfile: 'other',
  }
  await patch(p, { thread: { ...changes, needsAttention: true } })
  // CHECK late-usage-local-selection
  assert.deepEqual(
    await Promise.all([
      model.inputValue(),
      effort.inputValue(),
      fast.getAttribute('aria-checked'),
      profile.inputValue(),
    ]),
    ['chosen', 'high', 'true', 'extended'],
  )
  await p.getByText('当前权限模式：standard', { exact: true }).waitFor()
  assert.ok(await button(p, '应用模型').isDisabled())
  assert.ok(await button(p, '应用权限模式').isDisabled())
  await patch(p, { thread: changes })
  await button(p, '应用模型').click()
  const { requests, commands } = await p.evaluate(() => ({ requests: reads, commands: writes }))
  // CHECK late-usage-same-subject
  assert.deepEqual(requests, ['models', 'profiles'])
  assert.deepEqual(commands, [{ kind: 'settings', model: 'chosen', effort: 'high', serviceTier: 'fast' }])
})

test('模型切回初始项时仍重置为目录默认推理，档位开关来回一次不发送清空指令', async (t) => {
  const p = await component(t)
  const { model, effort, fast } = await setup(p)
  await effort.selectOption('high')
  await fast.click()
  await model.selectOption('chosen')
  await model.selectOption('initial')
  // CHECK late-usage-model-return
  assert.equal(await effort.inputValue(), 'low')
  assert.equal(await fast.getAttribute('aria-checked'), 'true')
  await fast.click()
  await button(p, '应用模型').click()
  // CHECK late-usage-tier-return
  assert.deepEqual(await p.evaluate(() => writes), [{ kind: 'settings', model: 'initial', effort: 'low' }])
})

const group = (id, usedPercent, durationMinutes) => ({
  id,
  label: '组' + id,
  windows: [{ kind: 'primary', durationMinutes, usedPercent, resetsAt: null }],
})
const first = group('甲', 10, 240),
  second = group('乙', 75, 1440)
const limits = { available: true, updatedAt: 1, items: [first, second] }
test('折叠的次行跟随首组和过期标志变化，展开后展示当前窗口且悬停提示同步', async (t) => {
  const p = await component(t, { viewport: { width: 345, height: 620 } })
  await mount(p, 'SessionStatusBar.vue', {
    thread: { id: 'sample', model: 'a'.repeat(70) },
    fields: ['model', 'quota', 'resetTime', 'resetCountdown'],
    limits,
    quotaStale: false,
    canOpenSettings: false,
  })
  const reset = p.locator('.quota-reset-control')
  const quota = p.locator('.quota-control')
  const show = button(p, '展开会话状态')
  await show.waitFor()
  await show.hover()
  // CHECK late-usage-expand-hover
  assert.equal(await show.getAttribute('title'), '展开会话状态')
  assert.equal(await reset.count(), 1)
  assert.ok(await reset.isHidden())
  assert.match(await reset.textContent(), /重置 4h —/)
  await patch(p, { limits: { ...limits, items: [second, first] }, quotaStale: true })
  await tick(p)
  // CHECK late-usage-hidden
  assert.ok(await reset.isHidden())
  assert.match(await reset.textContent(), /重置 1d — · 旧/)
  assert.match(await quota.getAttribute('title'), /25% · 上次读取/)
  await show.click()
  await reset.hover()
  assert.equal(await reset.getAttribute('title'), '额度重置时间（浏览器本地时间）：1d 未知 · 上次读取')
  const hide = button(p, '收起会话状态')
  await hide.hover()
  // CHECK late-usage-collapse-hover
  assert.equal(await hide.getAttribute('title'), '收起会话状态')
  await patch(p, { limits: null, quotaStale: false })
  await tick(p)
  // CHECK late-usage-expanded
  assert.ok(await reset.isVisible())
  assert.equal(await quota.count(), 0)
  assert.match(await reset.textContent(), /重置 —/)
  assert.equal(await reset.getAttribute('title'), '额度重置时间（浏览器本地时间）：未知')
})

test('额度详情已打开时接收最新有效组并移除旧窗口，后续权限失效清除窗口及读取时间', async (t) => {
  const p = await component(t)
  await mount(p, 'QuotaDetailsDialog.vue', { limits, stale: true })
  await p.getByText('组甲', { exact: true }).waitFor()
  const sample = group('丙', 42, 360)
  await patch(p, { limits: { ...limits, items: [sample] }, stale: false })
  const rows = p.getByRole('progressbar')
  // CHECK late-usage-replace
  assert.equal(await rows.count(), 1)
  assert.equal(await rows.getAttribute('aria-label'), '组丙 6 小时 剩余额度')
  assert.equal(await rows.getAttribute('value'), '58')
  assert.equal(await p.getByText(/组甲|组乙|上次有效额度/).count(), 0)
  await patch(p, { limits: null })
  // CHECK late-usage-revoked
  await p.getByText(/账户额度不可用/).waitFor()
  assert.equal(await p.getByText(/更新于|上次有效额度|组丙/).count(), 0)
  assert.equal(await rows.count(), 0)
})
