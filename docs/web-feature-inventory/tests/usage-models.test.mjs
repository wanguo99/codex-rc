import { assert, button, component, emitted, patch, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const current = {
  id: 'shared',
  model: 'base',
  reasoningEffort: ' medium ',
  serviceTier: null,
  permissionProfile: 'fallback',
}
const choices = ['low', 'medium', 'high'].map((reasoningEffort) => ({ reasoningEffort }))
const catalog = [
  {
    model: 'base',
    displayName: '合成基础模型',
    supportedReasoningEfforts: choices,
    defaultReasoningEffort: 'high',
    serviceTiers: [{ id: 'PRIORITY' }],
  },
  {
    model: 'another',
    supportedReasoningEfforts: choices,
    defaultReasoningEffort: 'low',
    serviceTiers: [{ id: 'express', name: 'FaSt' }],
  },
  { model: 'plain', supportedReasoningEfforts: choices, defaultReasoningEffort: 'max' },
  { model: 'lite', supportedReasoningEfforts: null, serviceTiers: null },
]
const permissions = {
  current: 'default',
  items: [
    { id: 'default', allowed: true, description: '当前权限' },
    { id: 'limited', allowed: true, description: '仅后续轮次生效' },
    { id: 'locked', allowed: false },
  ],
}

const fields = (p) => {
  const dialog = p.getByRole('dialog', { name: '模型与权限设置' })
  const select = (name) => dialog.getByRole('combobox', { name, exact: true })
  return {
    dialog,
    model: select('模型'),
    effort: select('推理强度'),
    profile: select('后续轮次权限模式'),
    fast: dialog.getByRole('switch', { name: 'Fast' }),
    applyModel: button(dialog, '应用模型'),
    applyProfile: button(dialog, '应用权限模式'),
    close: button(dialog, '关闭模型与权限设置'),
    cancel: button(dialog, '关闭'),
  }
}

const setup = async (p, opts = {}) => {
  await p.evaluate(
    async ({ current, catalog, permissions, opts }) => {
      window.writes = []
      window.reads = []
      window.waits = {}
      const read = (key, value) => async (signal) => {
        window.reads.push({ key, signal })
        if (opts.deferred) {
          window.waits[key] = Promise.withResolvers()
          await window.waits[key].promise
        }
        if (opts[key] === 'failed') throw new Error(key + '读取失败')
        if (opts[key] === 'unknown') throw null
        return value
      }
      await window.mount(
        'ModelPermissionsDialog.vue',
        {
          thread: { ...current, ...opts.thread },
          canChange: opts.canChange ?? true,
          readModels: read('models', { available: true, items: opts.items ?? catalog }),
          readProfiles: read('profiles', opts.permissions ?? permissions),
          applySettings: opts.noSubmit
            ? undefined
            : async (command) => {
                window.writes.push(command)
                if (opts.saving) {
                  window.waits.save = Promise.withResolvers()
                  await window.waits.save.promise
                }
                if (opts.error) throw opts.error
              },
        },
        {},
        ['close'],
      )
    },
    { current, catalog, permissions, opts },
  )
  if (!opts.deferred) await gone(p.getByText('读取原生配置…'))
  return fields(p)
}

const writes = (p) => p.evaluate(() => window.writes)
const closeEvents = (p) => emitted(p).then((calls) => calls.map(([key]) => key))
const activate = (node, key) => (['click', 'tap'].includes(key) ? node[key]() : node.press(key))

test('并发读取模型和权限，等待两者结束，卸载中止两条过期读取', async (t) => {
  const p = await component(t)
  const { model, effort, profile, fast, applyModel, applyProfile, close } = await setup(p, { deferred: true })
  // CHECK usage-loading
  await p.getByText('读取原生配置…').waitFor()
  assert.deepEqual(await p.evaluate(() => window.reads.map((x) => x.key)), ['models', 'profiles'])
  for (const el of [model, effort, profile, fast, applyModel, applyProfile]) assert(await el.isDisabled())
  assert(await close.isEnabled())
  await p.evaluate(() => window.waits.models.resolve())
  await tick(p)
  // CHECK usage-wait-both
  assert(await model.isDisabled())
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK usage-abort
  assert.deepEqual(await p.evaluate(() => window.reads.map((x) => x.signal.aborted)), [true, true])
  await p.evaluate(() => window.waits.profiles.resolve())
  await tick(p)
  assert.deepEqual(await writes(p), [])
})

test('两份列表独立报错，保留可用操作，当前权限可回退会话值或未知', async (t) => {
  const p = await component(t)
  const { dialog, model, profile, applyModel, applyProfile } = await setup(p, { models: 'failed' })
  // CHECK usage-model-failure
  await dialog.getByRole('alert').getByText('models读取失败').waitFor()
  assert(await model.isDisabled())
  await profile.selectOption('limited')
  assert(await applyProfile.isEnabled())
  await setup(p, { profiles: 'failed' })
  // CHECK usage-profile-failure
  await dialog.getByText('profiles读取失败').waitFor()
  await dialog.getByText('当前权限模式：fallback').waitFor()
  assert(await profile.isDisabled())
  assert(await applyModel.isEnabled())
  await setup(p, { models: 'unknown', profiles: 'unknown', thread: { permissionProfile: null } })
  // CHECK usage-both-failed
  await dialog.getByText('模型目录不可用。').waitFor()
  await dialog.getByText('权限模式不可用。').waitFor()
  await dialog.getByText('当前权限模式：未知').waitFor()
  await setup(p, { items: [], permissions: { current: null, items: [] } })
  // CHECK usage-empty-models
  for (const el of [model, profile, applyModel, applyProfile]) assert(await el.isDisabled())
  assert.deepEqual(await writes(p), [])
})

test('模型、默认推理、未知推理、空选择、无档位和不可见模型', async (t) => {
  const p = await component(t)
  const { dialog, model, effort, fast, applyModel } = await setup(p)
  await dialog.getByText('设置仅作用于当前连接和会话的后续轮次。').waitFor()
  // CHECK usage-options
  assert.deepEqual(await model.locator('option').allTextContents(), [
    '请选择模型',
    '合成基础模型',
    'another',
    'plain',
    'lite',
  ])
  assert.equal(await effort.inputValue(), 'medium')
  await model.selectOption('another')
  // CHECK usage-default-effort
  assert.equal(await effort.inputValue(), 'low')
  await model.selectOption('plain')
  // CHECK usage-invalid-default
  assert.equal(await effort.inputValue(), '')
  assert(await fast.isDisabled())
  assert(await effort.isEnabled())
  await model.selectOption('lite')
  // CHECK usage-no-efforts
  assert(await effort.isDisabled())
  await model.selectOption('')
  // CHECK usage-placeholder
  assert(await applyModel.isDisabled())
  assert(await fast.isDisabled())
  await setup(p, { thread: { reasoningEffort: 'old' } })
  // CHECK usage-retired-effort
  assert.match(await effort.evaluate((e) => e.selectedOptions[0].text), /old（当前值，目录未提供）/)
  await applyModel.click()
  assert.deepEqual(await writes(p), [{ kind: 'settings', model: 'base' }])
  await setup(p, { thread: { model: 'retired', reasoningEffort: 'low' } })
  // CHECK usage-retired-model
  assert.equal(await model.evaluate((e) => e.selectedOptions[0].text), 'retired（目录未提供）')
  assert(await applyModel.isDisabled())
  await setup(p, { thread: { model: null, reasoningEffort: null } })
  assert.equal(await model.inputValue(), '')
  assert.equal(await effort.inputValue(), '')
})

test('模型变更的 Fast 匹配、继承、转换和清除均按实际档位 ID 处理', async (t) => {
  const p = await component(t)
  const { model, fast, applyModel } = await setup(p, { thread: { serviceTier: 'priority' } })
  // CHECK usage-active-tier
  assert(await fast.isChecked())
  await model.selectOption('another')
  assert(await fast.isChecked())
  await applyModel.click()
  // CHECK usage-adapt-tier
  assert.deepEqual(await writes(p), [
    { kind: 'settings', model: 'another', effort: 'low', serviceTier: 'express' },
  ])
  await setup(p, { thread: { serviceTier: 'fast' } })
  await model.selectOption('lite')
  assert(await fast.isDisabled())
  await applyModel.click()
  // CHECK usage-clear-tier
  assert.deepEqual(await writes(p), [{ kind: 'settings', model: 'lite', serviceTier: null }])
  await setup(p, { thread: { serviceTier: 'other' } })
  assert(!(await fast.isChecked()))
  await applyModel.click()
  // CHECK usage-preserve-tier
  assert.deepEqual(await writes(p), [{ kind: 'settings', model: 'base', effort: 'medium' }])
  await setup(p, { thread: { model: 'another', serviceTier: 'express' } })
  assert(await fast.isChecked())
  await model.selectOption('lite')
  assert(!(await fast.isChecked()))
  await applyModel.click()
  // CHECK usage-custom-tier
  assert.deepEqual(await writes(p), [{ kind: 'settings', model: 'lite' }])
  await setup(p, { thread: { model: 'lite', serviceTier: 'FAST' } })
  assert(await fast.isChecked())
  await fast.click()
  // CHECK usage-old-tier
  assert(await fast.isDisabled())
  await applyModel.click()
  assert.deepEqual(await writes(p), [{ kind: 'settings', model: 'lite', serviceTier: null }])
})

test('权限说明、策略限制、无效项选择与同值禁用', async (t) => {
  const p = await component(t)
  const { dialog, profile, applyProfile } = await setup(p)
  // CHECK usage-profile-current
  assert.equal(await profile.inputValue(), 'default')
  await dialog.getByText('当前权限模式：default').waitFor()
  await dialog.getByText('当前权限', { exact: true }).waitFor()
  assert(await applyProfile.isDisabled())
  await profile.selectOption('limited')
  // CHECK usage-profile-description
  await dialog.getByText('仅后续轮次生效', { exact: true }).waitFor()
  assert(await applyProfile.isEnabled())
  await profile.selectOption('')
  // CHECK usage-profile-placeholder
  assert(await applyProfile.isDisabled())
  assert.equal(await dialog.getByText('仅后续轮次生效', { exact: true }).count(), 0)
  const locked = profile.locator('option[value="locked"]')
  // CHECK usage-profile-denied
  assert(await locked.isDisabled())
  assert.equal(await locked.textContent(), 'locked（策略限制）')
  await profile.evaluate((el) => {
    el.value = 'locked'
    el.dispatchEvent(new Event('change', { bubbles: true }))
  })
  assert(await applyProfile.isDisabled())
  assert.deepEqual(await writes(p), [])
})

test('只有写入资格完备时才能操作 Fast 和应用，勿扰仅隐藏待处理解释', async (t) => {
  const p = await component(t)
  const { dialog, model, profile, fast, applyProfile, applyModel } = await setup(p)
  const warning = dialog.getByText(/请先处理实际待交互请求/)
  for (const reason of ['needsAttention', 'pendingUncertain']) {
    await patch(p, { thread: { ...current, [reason]: true }, muted: false })
    // CHECK usage-pending-settings
    await warning.waitFor()
    await model.selectOption('another')
    await profile.selectOption('limited')
    for (const el of [applyModel, applyProfile, fast]) assert(await el.isDisabled())
    await patch(p, { muted: true })
    // CHECK usage-muted-pending
    await gone(warning)
    for (const el of [applyModel, applyProfile, fast]) assert(await el.isDisabled())
  }
  await patch(p, { thread: current, canChange: false })
  // CHECK usage-preview-only
  assert(await model.isEnabled())
  assert(await profile.isEnabled())
  for (const el of [applyModel, applyProfile, fast]) assert(await el.isDisabled())
  await patch(p, { canChange: true })
  for (const el of [applyModel, applyProfile, fast]) assert(await el.isEnabled())
  assert.deepEqual(await writes(p), [])
})

test('各按键及手机触控分别开关 Fast，应用模型与应用权限隔离提交', async (t) => {
  const p = await component(t, phone)
  for (const key of ['tap', 'click', 'Enter', 'Space']) {
    const { dialog, model, effort, profile, fast, applyProfile, applyModel } = await setup(p)
    // CHECK usage-phone-select
    assert(
      await dialog.evaluate((node) =>
        Array.from(node.querySelectorAll('select')).every(
          (el) => el.getBoundingClientRect().right <= innerWidth && getComputedStyle(el).fontSize === '16px',
        ),
      ),
    )
    await activate(fast, key)
    // CHECK usage-fast-on
    assert(await fast.isChecked())
    await activate(fast, key)
    // CHECK usage-fast-off
    assert(!(await fast.isChecked()))
    await profile.selectOption('limited')
    await effort.selectOption('high')
    await activate(fast, key)
    assert.deepEqual(await writes(p), [])
    await activate(applyModel, key)
    // CHECK usage-apply-model
    assert.deepEqual(await writes(p), [
      { kind: 'settings', model: 'base', effort: 'high', serviceTier: 'PRIORITY' },
    ])
    assert.deepEqual(await closeEvents(p), ['close'])
    await setup(p)
    await model.selectOption('another')
    await activate(fast, key)
    await profile.selectOption('limited')
    await activate(applyProfile, key)
    // CHECK usage-apply-profile
    assert.deepEqual(await writes(p), [{ kind: 'permissions', permissions: 'limited' }])
    assert.deepEqual(await closeEvents(p), ['close'])
  }
})

test('保存中阻止重复发送、关闭和拖动遮罩退出，失败保留当前选择以便再次确认', async (t) => {
  const p = await component(t)
  const { dialog, model, effort, profile, fast, applyProfile, applyModel, close, cancel } = await setup(p, {
    saving: true,
  })
  await profile.selectOption('limited')
  await applyProfile.click()
  // CHECK usage-saving
  for (const item of [model, effort, profile, fast, applyProfile, applyModel, close, cancel])
    assert(await item.isDisabled())
  await dialog.press('Escape')
  await p.mouse.click(3, 3)
  await applyModel.evaluate((el) => el.dispatchEvent(new MouseEvent('click')))
  await applyProfile.evaluate((el) => el.dispatchEvent(new MouseEvent('click')))
  // CHECK usage-saving-close
  assert.deepEqual(await closeEvents(p), [])
  assert.deepEqual(await writes(p), [{ kind: 'permissions', permissions: 'limited' }])
  await p.evaluate(() => window.waits.save.reject(new Error('模拟未确认')))
  // CHECK usage-failed
  await dialog.getByRole('alert').getByText('模拟未确认').waitFor()
  assert.equal(await profile.inputValue(), 'limited')
  assert(await applyProfile.isEnabled())
  await applyProfile.click()
  await p.evaluate(() => window.waits.save.resolve())
  // CHECK usage-explicit-retry
  await gone(dialog.getByRole('alert'))
  assert.deepEqual(await closeEvents(p), ['close'])
  assert.equal((await writes(p)).length, 2)
  await setup(p, { noSubmit: true })
  await applyModel.click()
  // CHECK usage-no-submit
  await dialog.getByText('设置接口不可用。').waitFor()
  await setup(p, { error: 'untyped failure' })
  await applyModel.click()
  // CHECK usage-unconfirmed
  await dialog.getByText('设置未确认。').waitFor()
  assert.deepEqual(await closeEvents(p), [])
})

test('主工作台未使用的组件参数 base 和 mutate 仍可独立执行目录查询和设置回调', async (t) => {
  const p = await component(t)
  const base = '/api/v2/targets/synthetic/threads/shared'
  const requested = []
  await p.route('**' + base + '/*', (route) => {
    const tail = new URL(route.request().url()).pathname.slice(base.length)
    requested.push([tail, route.request().method()])
    return route.fulfill({ json: tail === '/models' ? { available: true, items: catalog } : permissions })
  })
  await p.evaluate(
    async ({ current, base }) => {
      const { bindSessionDevice } = await import('/src/api.ts')
      bindSessionDevice('inventory-device')
      window.writes = []
      await window.mount(
        'ModelPermissionsDialog.vue',
        {
          thread: current,
          base,
          canChange: true,
          mutate: async (...args) => window.writes.push(args),
        },
        {},
        ['close'],
      )
    },
    { current, base },
  )
  const { dialog, model, profile, applyModel, applyProfile } = fields(p)
  await gone(dialog.getByText(/读取原生/))
  // CHECK usage-base
  assert.deepEqual(requested.sort(), [
    ['/models', 'GET'],
    ['/permission-profiles', 'GET'],
  ])
  await model.selectOption('another')
  await applyModel.click()
  await profile.selectOption('limited')
  await applyProfile.click()
  // CHECK usage-mutate
  assert.deepEqual(await writes(p), [
    [base + '/settings', { model: 'another', effort: 'low' }, 'PATCH'],
    [base + '/settings', { permissions: 'limited' }, 'PATCH'],
  ])
})

test('键盘独立选择和确认推理强度，保存只送模型和支持的值，权限草案不混入', () =>
  workbench(async ({ page: p, open, settingsWrites }) => {
    await open()
    const { dialog, model, effort, profile, applyModel } = fields(p)
    await button(p, '推理强度：默认').press('Enter')
    await dialog.locator('option[value="fixture-model"]').waitFor({ state: 'attached' })
    await model.focus()
    await p.keyboard.press('ArrowDown')
    // CHECK usage-key-model
    assert.equal(await model.inputValue(), 'fixture-next')
    assert.equal(await effort.inputValue(), 'high')
    await p.keyboard.press('ArrowUp')
    assert.equal(await model.inputValue(), 'fixture-model')
    await effort.press('ArrowDown')
    // CHECK usage-key-effort
    assert.equal(await effort.inputValue(), 'medium')
    await profile.press('ArrowDown')
    // CHECK usage-key-profile
    assert.equal(await profile.inputValue(), 'fixture-narrow')
    assert.deepEqual(settingsWrites, [])
    await applyModel.press('Enter')
    await gone(dialog)
    const [{ connectionEpoch, operationId, ...body }] = settingsWrites
    assert(operationId)
    assert.equal(connectionEpoch, 'east-epoch')
    // CHECK usage-submit-effort
    assert.deepEqual(body, { model: 'fixture-model', effort: 'medium' })
    await button(p, '推理强度：medium').waitFor()
  }))

test('更新前重新读取控制状态，出现待交互后阻止权限命令到达设置接口', () =>
  workbench(async ({ page: p, controls, open, settingsWrites }) => {
    await open()
    const { dialog, profile, applyProfile } = fields(p)
    await button(p, '模型与权限：fixture-model').click()
    await profile.selectOption('fixture-narrow')
    controls.controlStatusOverride = { needsAttention: true }
    await applyProfile.click()
    // CHECK usage-preflight
    await dialog.getByText('会话状态已变化，请刷新后重新操作。').waitFor()
    assert.deepEqual(settingsWrites, [])
    assert.equal(await profile.inputValue(), 'fixture-narrow')
    assert(await applyProfile.isDisabled())
  }))

test('原生运行中会话允许单独更新后续权限，其他模型草稿不会写入', () =>
  workbench(
    async ({ page: p, open, settingsWrites }) => {
      await open()
      const { dialog, model, profile, applyProfile, fast } = fields(p)
      await button(p, '模型与权限：fixture-model').tap()
      await model.selectOption('fixture-next')
      await fast.tap()
      await profile.selectOption('fixture-narrow')
      await applyProfile.tap()
      await gone(dialog)
      const [{ connectionEpoch, operationId, ...body }] = settingsWrites
      // CHECK usage-active-profile
      assert.deepEqual(body, { permissions: 'fixture-narrow' })
      assert(operationId)
      assert.equal(connectionEpoch, 'east-epoch')
      await button(p, '模型与权限：fixture-model').waitFor()
    },
    phone,
    async ({ controls }) => {
      controls.controlStatusOverride = { status: 'active', activeTurnId: 'synthetic-live' }
    },
  ))

test('工作台中的设置被拒绝时说明未执行，不自动补发', () =>
  workbench(async ({ page: p, open }) => {
    const sent = []
    await p.route('**/targets/east/threads/shared/settings', (route) => {
      const request = route.request()
      const body = request.postDataJSON()
      sent.push([request.method(), body.model])
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          operationId: body.operationId,
          action: 'settings',
          state: 'rejected',
          reviewed: false,
          updatedAt: 3,
          accepted: false,
        },
      })
    })
    await open()
    const { dialog, model, applyModel } = fields(p)
    await button(p, '模型与权限：fixture-model').click()
    await model.selectOption('fixture-next')
    await applyModel.click()
    // CHECK usage-reject
    await dialog.getByText('操作未执行。').waitFor()
    assert.equal(await model.inputValue(), 'fixture-next')
    await tick(p)
    assert.deepEqual(sent, [['PATCH', 'fixture-next']])
  }))

test('设置未确认时留在原窗口，只跟踪已有操作，不重放', () =>
  workbench(async ({ page: p, open }) => {
    const sent = []
    await p.route('**/targets/east/threads/shared/settings', (route) => {
      const body = route.request().postDataJSON()
      sent.push(body.operationId)
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          operationId: body.operationId,
          action: 'permissions',
          state: 'unknown',
          reviewed: false,
          updatedAt: 3,
          accepted: true,
        },
      })
    })
    await open()
    const { dialog, profile, applyProfile } = fields(p)
    await button(p, '模型与权限：fixture-model').click()
    await profile.selectOption('fixture-narrow')
    await applyProfile.click()
    // CHECK usage-unknown
    await dialog.getByText('操作结果待核对。').waitFor()
    assert.equal(await profile.inputValue(), 'fixture-narrow')
    await tick(p)
    assert.equal(sent.length, 1)
    assert(sent[0])
  }))

test('触摸遮罩分别关闭设置及额度，点按面板内部保留窗口，原生选择器的结果单独模拟', () =>
  workbench(async ({ page: p, open, settingsWrites }) => {
    await open()
    for (const [name, title] of [
      [/模型与权限：/, '模型与权限设置'],
      [/额度 75%/, '账户额度'],
    ]) {
      const trigger = button(p.locator('.session-status-bar'), name)
      await trigger.tap()
      const panel = p.getByRole('dialog', { name: title })
      await panel.getByRole('heading').tap()
      assert(await panel.isVisible())
      if (title === '模型与权限设置') {
        const { model, effort, profile } = fields(p)
        await effort.selectOption('medium')
        // CHECK usage-phone-effort
        assert.equal(await effort.inputValue(), 'medium')
        await model.selectOption('fixture-next')
        // CHECK usage-phone-model
        assert.equal(await effort.inputValue(), 'high')
        await profile.selectOption('fixture-narrow')
        // CHECK usage-phone-profile
        assert.equal(await profile.inputValue(), 'fixture-narrow')
      }
      await p.touchscreen.tap(2, 2)
      // CHECK usage-phone-backdrop
      await gone(panel)
    }
    assert.deepEqual(settingsWrites, [])
  }, phone))
