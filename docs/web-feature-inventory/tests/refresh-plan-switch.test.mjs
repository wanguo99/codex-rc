import { assert, button, component, patch, test } from './harness.mjs'
import { phone, swipe, workbench } from './workbench.mjs'
import { adjust, progress } from './refresh-plan-progress.mjs'

const plan = (p) => p.getByRole('dialog', { name: '工作计划', exact: true })
const mode = (root) => root.getByRole('checkbox', { name: 'Plan 模式' })
const fixture = async (ctx) => {
  const { page, a, versions, commandRecords } = ctx
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  const base = '**/targets/east/threads/shared/'
  Object.assign(a, { collaborationMode: 'default', modeRevision: 'a'.repeat(32) })
  ctx.switches = []
  await page.route(base + 'details?*', (r) => r.fulfill({ json: { ...scope, thread: a } }))
  await page.route(base + 'collaboration?*', (r) =>
    r.fulfill({ json: { ...scope, mode: a.collaborationMode, revision: a.modeRevision, supported: true } }),
  )
  await page.route(base + 'settings', (r) => {
    const body = r.request().postDataJSON()
    ctx.switches.push([r.request().method(), body.collaborationMode, body.expectedModeRevision])
    a.collaborationMode = body.collaborationMode
    a.modeRevision = String(ctx.switches.length).repeat(32)
    const reply = {
      ...scope,
      state: 'confirmed',
      operationId: body.operationId,
      action: 'settings',
      updatedAt: 4,
      reviewed: false,
    }
    commandRecords.push(reply)
    return r.fulfill({ json: reply })
  })
}

for (const touch of [true, false]) {
  test('浮窗按复选框、标签' + (touch ? '触摸' : '点击及空格') + '往返切换，输入区和预检版本逐次跟随', () =>
    workbench(
      async ({ page: p, open, input, switches, commandWrites }) => {
        await open()
        await input.fill('仍待确认的聊天内容')
        await button(p.locator('.chat-header'), '工作计划').click()
        const panel = plan(p)
        const label = panel.locator('.plan-mode')
        const toggle = mode(panel)
        const sender = mode(p.locator('.composer-status'))
        await panel.locator('.plan-mode input:enabled:not(:checked)').waitFor()
        // CHECK fresh-mode-label
        assert.match(await label.getAttribute('title'), /其他客户端，保留当前草稿/)
        const act = touch ? 'tap' : 'click'
        const actions = [() => toggle[act](), () => label[act]({ position: { x: 33, y: 22 } })]
        if (!touch) actions.push(() => toggle.press('Space'))
        for (const trigger of actions) {
          for (const entering of [true, false]) {
            const revision = (switches.length ? String(switches.length) : 'a').repeat(32)
            const before = switches.length
            await trigger()
            await panel
              .locator('.plan-mode input:enabled' + (entering ? ':checked' : ':not(:checked)'))
              .waitFor()
            // CHECK fresh-mode-switch
            assert.deepEqual(switches.slice(before), [['PATCH', entering ? 'plan' : 'default', revision]])
            assert.equal(await sender.isChecked(), entering)
            assert.equal(await input.inputValue(), '仍待确认的聊天内容')
          }
        }
        assert.deepEqual(commandWrites, [])
      },
      touch ? phone : {},
      fixture,
    ),
  )
}

test('旧会话留下的开关回调不能把手势带入另一个会话', async (t) => {
  const p = await component(t)
  const writes = await p.evaluate(async () => {
    const { usePlanMode } = await import('/src/workspace/planMode.ts')
    const { createApp, h, ref } = window.Vue
    const selected = ref({ threadId: 'first' })
    const calls = []
    const ready = (scope) => scope.threadId === selected.value.threadId
    const commands = {
      control: ref({
        thread: { modeRevision: 'a', status: 'idle', flags: [], collaborationMode: 'default' },
      }),
      canSettings: ref(true),
      async submit(body) {
        calls.push([selected.value.threadId, body.collaborationMode])
        return false
      },
    }
    let model
    const app = createApp({
      setup() {
        model = usePlanMode(commands, selected, ready)
        return () => h('section')
      },
    })
    app.mount('#app')
    const first = model.control.value
    selected.value = { threadId: 'next' }
    first.toggle()
    model.control.value.toggle()
    app.unmount()
    return calls
  })
  // CHECK fresh-mode-stale
  assert.deepEqual(writes, [['next', 'plan']])
})

test('浮窗缺少当前会话控制时隐藏开关，模式未定或连接只读时保留明确状态', async (t) => {
  const p = await component(t)
  const panel = plan(p)
  const toggle = mode(panel)
  const label = panel.locator('.plan-mode')
  await progress(p, { section: 'plan', noMode: true })
  await button(panel, '更新工作计划').waitFor()
  // CHECK fresh-mode-hidden
  assert.equal(await toggle.count(), 0)
  await progress(p, { section: 'plan', thread: { collaborationMode: null } })
  await panel.getByText('启用 Plan').waitFor()
  // CHECK fresh-mode-unknown
  assert.ok(await toggle.evaluate((el) => el.indeterminate && !el.disabled))
  await adjust(p, { modeRevision: null })
  await patch(p, { mode: { enabled: false, changing: false } })
  // CHECK fresh-mode-unverified
  assert.equal((await label.innerText()).trim(), 'Plan 待核对')
  assert.match(await label.getAttribute('title'), /无法核实原生设置/)
  assert.ok(await toggle.isDisabled())
  await progress(p, { section: 'plan', thread: { collaborationMode: 'plan' } })
  await p.evaluate(() => (window.props.writable = () => false))
  // CHECK fresh-mode-readonly
  assert.ok(await toggle.isChecked())
  assert.ok(await toggle.isDisabled())
  await progress(p, { section: 'plan', delay: true })
  assert.equal(await toggle.count(), 0)
  await p.evaluate(() => window.finishRead())
  await p.evaluate(() => {
    sample.delay = true
    window.props.requestPlan = async () => new Promise((done) => (window.finishPlan = done))
  })
  await button(panel, '刷新').click()
  // CHECK fresh-mode-loading
  assert.ok(await toggle.isDisabled())
  await p.evaluate(() => window.finishRead())
  await button(panel, '更新工作计划').click()
  await button(panel, '正在发送…').waitFor()
  // CHECK fresh-mode-sending
  assert.ok(await toggle.isDisabled())
  await p.evaluate(() => window.finishPlan(''))
  assert.ok(await toggle.isEnabled())
  assert.ok(await button(panel, '更新工作计划').isDisabled())
})

test('读取计划工具和待核对回执时禁止任务侧滑，申请应用时另锁定模式开关', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('fixture-plan')
    api.bindMutationReadiness(() => true)
  })
  const scope = { targetId: 'example', epoch: 'live' }
  const gate = Promise.withResolvers()
  let pending = true
  await p.route('**/targets/example/plan-tool*', async (r) => {
    await gate.promise
    await r.fulfill({
      json: {
        ...scope,
        enabled: true,
        effective: true,
        writable: true,
        reason: null,
        revision: 'd'.repeat(64),
        pendingOperationId: pending ? '00000000-0000-4000-8000-000000000001' : null,
      },
    })
  })
  await p.route('**/targets/example/threads/fixture/plan-release*', (r) =>
    r.fulfill({
      json: { ...scope, threadId: 'fixture', enabled: true, state: 'ready', revision: 'e'.repeat(64) },
    }),
  )
  const panel = plan(p)
  const locked = async () => {
    await swipe(panel.locator('.dialog-body'), 64, 168, 0, 'hold')
    assert.equal(await p.locator('[data-swipe=task]').count(), 0)
  }
  const tools = panel.locator('.plan-tool summary')
  await progress(p, { section: 'plan' })
  await tools.click()
  try {
    await panel.getByText('正在核对配置…').waitFor()
    // CHECK fresh-swipe-tool-reading
    await locked()
  } finally {
    gate.resolve()
  }
  await panel.getByText(/保存结果待核对/).waitFor()
  await tools.click()
  // CHECK fresh-swipe-tool-receipt
  await locked()
  pending = false
  await progress(p, { section: 'plan' })
  await tools.click()
  await button(panel, '应用到原会话').click()
  await button(p, '确认应用').waitFor()
  // CHECK fresh-swipe-release
  await locked()
  assert.ok(await mode(panel).isDisabled())
  await button(panel, '取消').click()
  assert.ok(await mode(panel).isEnabled())
  await swipe(panel.locator('.dialog-body'), 64, 168, 0, 'hold')
  assert.equal(await p.locator('[data-swipe=task]').count(), 1)
})

test('保存工具配置期间暂时禁止任务返回，未提交的确认步骤本身不占用侧滑锁', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('fixture-plan')
    api.bindMutationReadiness(() => true)
  })
  const gate = Promise.withResolvers()
  const scope = { targetId: 'example', epoch: 'live' }
  let enabled = true
  await p.route('**/targets/example/plan-tool*', async (r) => {
    if (r.request().method() === 'PATCH') {
      enabled = false
      await gate.promise
      return r.fulfill({
        json: {
          ...scope,
          threadId: null,
          action: 'plan_tool',
          state: 'confirmed',
          operationId: r.request().postDataJSON().operationId,
          reviewed: false,
          updatedAt: 3,
        },
      })
    }
    return r.fulfill({
      json: { ...scope, enabled, effective: enabled, writable: true, reason: null, revision: 'd'.repeat(64) },
    })
  })
  await progress(p, { section: 'plan' })
  const body = plan(p).locator('.dialog-body')
  const frames = p.locator('[data-swipe=task]')
  await p.locator('.plan-tool summary').click()
  await button(p, '关闭计划工具').click()
  await swipe(body, 60, 180, 0, 'hold')
  // CHECK fresh-swipe-tool-confirm
  assert.equal(await frames.count(), 1)
  await body.dispatchEvent('touchcancel')
  await frames.waitFor({ state: 'detached' })
  await button(p, '确认关闭').click()
  try {
    await p.getByText('正在保存…').waitFor()
    await swipe(body, 60, 180, 0, 'hold')
    // CHECK fresh-swipe-tool-saving
    assert.equal(await frames.count(), 0)
  } finally {
    gate.resolve()
  }
  await button(p, '开启计划工具').waitFor()
  await swipe(body, 60, 180, 0, 'hold')
  assert.equal(await frames.count(), 1)
})

test('手机点按输入区 Plan 标签文字开启和退出，保留草稿且不发消息', () =>
  workbench(
    async ({ page: p, open, input, switches, commandWrites }) => {
      await open()
      await input.fill('还没有发送')
      const sender = p.locator('.composer-status')
      const label = sender.locator('.plan-mode')
      await sender.locator('.plan-mode input:enabled:not(:checked)').waitFor()
      const point = { position: { x: 33, y: 22 } }
      await label.tap(point)
      await sender.locator('.plan-mode input:enabled:checked').waitFor()
      // CHECK fresh-sender-label-on
      assert.deepEqual(switches, [['PATCH', 'plan', 'a'.repeat(32)]])
      await label.tap(point)
      await sender.locator('.plan-mode input:enabled:not(:checked)').waitFor()
      // CHECK fresh-sender-label-off
      assert.deepEqual(switches.slice(1), [['PATCH', 'default', '1'.repeat(32)]])
      assert.equal(await input.inputValue(), '还没有发送')
      assert.deepEqual(commandWrites, [])
    },
    phone,
    fixture,
  ))
