import { assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

const fixture = async (ctx) => {
  const { page: p, versions, a, commandRecords } = ctx
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  const base = '**/targets/east/threads/shared/'
  const mode = { writes: [], checks: 0 }
  ctx.switching = mode
  Object.assign(a, { collaborationMode: 'default', modeRevision: 'a'.repeat(32) })
  await p.route(base + 'collaboration?*', (route) => {
    mode.checks++
    return route.fulfill({
      json: {
        ...scope,
        supported: true,
        mode: a.collaborationMode,
        revision: a.modeRevision,
        ...mode.override,
      },
    })
  })
  await p.route(base + 'settings', async (route) => {
    const body = route.request().postDataJSON()
    mode.writes.push(body)
    await mode.hold?.promise
    const op = {
      ...scope,
      state: mode.state ?? 'confirmed',
      operationId: body.operationId,
      action: 'settings',
      reviewed: false,
      updatedAt: 3,
    }
    if (op.state === 'confirmed' && !mode.stale) {
      a.collaborationMode = body.collaborationMode
      a.modeRevision = String(mode.writes.length).repeat(32)
    }
    commandRecords.push(op)
    return route.fulfill({ json: op })
  })
}

test('桌面键盘、标签与复选框都能切换 Plan，提示只显示一次且可以显式关闭', () =>
  workbench(
    async ({ page: p, open, input, switching, commandWrites }) => {
      await open()
      await input.fill('讨论时保留我的输入')
      const mode = p.getByRole('checkbox', { name: 'Plan 模式' })
      const wait = (on) =>
        p.locator('.plan-mode input:enabled' + (on ? ':checked' : ':not(:checked)')).waitFor()
      await wait(false)
      const note = button(p, '关闭模式提示')
      // CHECK planning-mode-title
      assert.match(await p.locator('.plan-mode').getAttribute('title'), /其他客户端/)
      await mode.press('Space')
      await wait(true)
      // CHECK planning-mode-key
      await p.getByText(/其他客户端也会切到 Plan/).waitFor()
      await note.click()
      // CHECK planning-dismiss
      await gone(note)
      await mode.press('Space')
      await wait(false)
      await p.locator('.plan-mode').click({ position: { x: 33, y: 22 } })
      await wait(true)
      // CHECK planning-mode-once planning-mode-label
      assert(await note.isHidden())
      await p.locator('.plan-mode').click({ position: { x: 33, y: 22 } })
      await wait(false)
      await mode.click()
      await wait(true)
      await mode.click()
      await wait(false)
      // CHECK planning-mode-mouse
      assert.deepEqual(
        switching.writes.map((b) => b.collaborationMode),
        ['plan', 'default', 'plan', 'default', 'plan', 'default'],
      )
      assert.equal(switching.checks, 6)
      assert.equal(await input.inputValue(), '讨论时保留我的输入')
      assert.deepEqual(commandWrites, [])
    },
    {},
    fixture,
  ))

test('预检返回过期身份或版本时不写入，进行中的切换、拒绝和并发模式变化分别提示', () =>
  workbench(
    async ({ page: p, open, switching }) => {
      await open()
      const mode = p.getByRole('checkbox', { name: 'Plan 模式' })
      const ready = () => p.locator('.plan-mode input:enabled').waitFor()
      await ready()
      switching.override = { revision: 'b'.repeat(32) }
      await mode.click()
      await ready()
      // CHECK planning-mode-recheck
      await p
        .getByText(/会话模式已变化，请重新核对/)
        .first()
        .waitFor()
      assert.deepEqual(switching.writes, [])
      switching.override = {}
      switching.hold = Promise.withResolvers()
      switching.state = 'rejected'
      await mode.click()
      try {
        await p
          .locator('.plan-mode')
          .filter({ hasText: /切换中/ })
          .waitFor()
        // CHECK planning-mode-busy
        assert(await mode.isDisabled())
      } finally {
        switching.hold.resolve()
      }
      await ready()
      // CHECK planning-mode-rejected
      await p
        .getByText(/未切换模式/)
        .first()
        .waitFor()
      switching.state = 'confirmed'
      switching.stale = true
      await mode.click()
      await ready()
      // CHECK planning-mode-stale
      await p.getByText(/模式已变化，请核对当前状态后再发消息/).waitFor()
      assert.equal(await mode.isChecked(), false)
    },
    {},
    fixture,
  ))

test('离开 Plan 或切换选择清理提示，缺少修订和未确认轮次不能切换', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { usePlanMode } = await import('/src/workspace/planMode.ts')
    const { createApp, h, ref, nextTick } = window.Vue
    const selected = ref({ target: 'a', threadId: 'one', epoch: 'a' })
    const control = ref({
      thread: { modeRevision: 'r', flags: [], status: 'idle', collaborationMode: 'default' },
    })
    const commands = {
      control,
      canSettings: ref(true),
      async submit(body) {
        control.value.thread.collaborationMode = body.collaborationMode
        return true
      },
    }
    let mode
    const app = createApp({
      setup() {
        mode = usePlanMode(commands, selected, () => true)
        return () => h('div')
      },
    })
    app.mount('#app')
    await mode.control.value.toggle()
    const note = mode.notice.value
    control.value.thread.collaborationMode = 'default'
    await nextTick()
    const reset = mode.notice.value
    mode.notice.value = '旧会话提示'
    selected.value = { target: 'b', threadId: 'two', epoch: 'b' }
    const flags = []
    for (const patch of [
      { flags: ['x'] },
      { activeTurnId: 'x' },
      { modeRevision: null },
      { pendingCount: 2 },
      { status: 'active' },
    ]) {
      const prev = control.value.thread
      control.value.thread = { ...prev, ...patch }
      flags.push(mode.control.value.enabled)
      control.value.thread = prev
    }
    const final = mode.notice.value
    app.unmount()
    return { note, reset, final, flags }
  })
  assert.match(result.note, /Plan/)
  // CHECK planning-hint-clear
  assert.deepEqual([result.reset, result.final], ['', ''])
  // CHECK planning-not-idle
  assert.deepEqual(result.flags, [false, false, false, false, false])
  await mount(p, 'workspace/ComposerStatus.vue', {
    thread: { attached: true },
    notice: '',
    control: { enabled: false, changing: false },
    retry: null,
  })
  // CHECK planning-no-revision
  await p.getByText('Plan 待核对').waitFor()
  assert.match(await p.locator('.plan-mode').getAttribute('title'), /无法核实/)
  await patch(p, { thread: { attached: false } })
  assert.equal(await p.locator('.plan-mode').count(), 0)
})

test('发送进度请求时锁定操作，失败可再发，成功保持禁用直至新阶段修订', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    window.callsToProgress = []
    await window.mount('workspace/PlanActions.vue', {
      scope: { target: 'east', threadId: 'task', epoch: 'e' },
      thread: { id: 'task', status: 'idle', collaborationMode: 'default' },
      environment: '演示',
      receivedSteps: false,
      writable: true,
      busy: false,
      requestPlan: async (_, text, signal) => {
        window.callsToProgress.push(text)
        signal.addEventListener('abort', () => (window.cancelled = true))
        return new Promise((resolve) => (window.done = resolve))
      },
    })
  })
  const action = button(p, '更新工作计划')
  // CHECK planning-idle-hint
  await p.getByText(/新开一轮核对进度/).waitFor()
  await action.click()
  await button(p, '正在发送…').waitFor()
  // CHECK planning-sending
  assert(await button(p, '正在发送…').isDisabled())
  await p.evaluate(() => window.done('合成核对失败'))
  await p.getByText('合成核对失败').waitFor()
  // CHECK planning-retry
  assert(await action.isEnabled())
  await action.click()
  await p.evaluate(() => window.done(''))
  await p.getByText(/已发送，等待 Codex 上报/).waitFor()
  assert(await action.isDisabled())
  const calls = await p.evaluate(() => window.callsToProgress)
  // CHECK planning-update-content
  assert(
    calls.every(
      (text) => /保留 Goal/.test(text) && /只核对进度，不启动开发/.test(text) && /工具不可用/.test(text),
    ),
  )
  await patch(p, { thread: { id: 'task', status: 'active', activeTurnId: 'a', planRevision: 'revision' } })
  await p.getByText(/向当前轮发送进度请求/).waitFor()
  // CHECK planning-reset-request
  assert(await action.isEnabled())
  await action.click()
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK planning-cancel-request
  assert(await p.evaluate(() => window.cancelled))
})
