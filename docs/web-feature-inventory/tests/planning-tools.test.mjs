import { assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, phone, workbench } from './workbench.mjs'

const ready = { id: 'shared', attached: true, status: 'idle', flags: [], goalRevision: 1 }
const target = { target: 'east', epoch: 'once' }
const waiting = 'd'.repeat(32)
const tools = async (t, withThread = true, overrides = {}) => {
  const p = await component(t, phone)
  const scope = { targetId: 'east', epoch: 'once' }
  const fixture = {
    tool: {
      ...scope,
      enabled: true,
      effective: true,
      reason: null,
      writable: true,
      revision: 'e'.repeat(64),
      ...overrides,
    },
    release: { ...scope, state: 'ready', enabled: true, threadId: 'shared', revision: 'c'.repeat(64) },
    writes: [],
    reads: [],
    operations: [],
  }
  await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('test-plan')
    api.bindMutationReadiness(() => true)
  })
  await p.route('**/api/v2/targets/east/**', (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    if (path.includes('/operations/')) {
      fixture.operations.push([req.method(), path])
      if (req.method() === 'POST') fixture.tool.pendingOperationId = null
      return route.fulfill({
        json: {
          ...scope,
          threadId: null,
          action: 'plan_tool',
          state: 'unknown',
          operationId: waiting,
          updatedAt: 1,
          reviewed: req.method() === 'POST',
          ...fixture.op,
        },
      })
    }
    const isTool = path.endsWith('/plan-tool')
    assert(isTool || path.endsWith('/plan-release'))
    if (req.method() === 'GET') {
      fixture.reads.push(isTool ? 'tool' : 'release')
      return route.fulfill({ json: isTool ? fixture.tool : fixture.release })
    }
    const body = req.postDataJSON()
    fixture.writes.push(body)
    if (fixture.refused)
      return route.fulfill({
        status: 409,
        json: { code: 'WRITE_REJECTED', phase: 'before_dispatch', nextAction: 'correct', detail: '合成拒绝' },
      })
    if (isTool && !fixture.stale)
      Object.assign(fixture.tool, { enabled: body.enabled, effective: body.enabled })
    return route.fulfill({
      json: {
        ...scope,
        threadId: isTool ? null : 'shared',
        action: isTool ? 'plan_tool' : 'plan_release',
        state: 'confirmed',
        operationId: body.operationId,
        updatedAt: 2,
        reviewed: false,
        ...fixture.change,
      },
    })
  })
  await mount(p, 'workspace/PlanToolSettings.vue', {
    scope: target,
    label: '演示目标',
    thread: withThread ? ready : undefined,
    disabled: false,
  })
  return { p, fixture, summary: p.locator('.plan-tool summary') }
}

for (const withThread of [true, false]) {
  const origin = withThread ? '工作计划' : '连接详情'
  test(origin + '支持键盘和指针开合设置、取消未写入的选择、锁定时丢弃确认界面', async (t) => {
    const { p, fixture, summary } = await tools(t, withThread)
    assert.deepEqual(fixture.reads, [])
    const disable = button(p, '关闭计划工具')
    for (const key of ['click', 'tap', 'Space', 'Enter']) {
      const flip = () => (['click', 'tap'].includes(key) ? summary[key]() : summary.press(key))
      await flip()
      // CHECK planning-tool-open
      await disable.waitFor()
      await disable.click()
      await button(p, '确认关闭').waitFor()
      await flip()
      // CHECK planning-tool-close
      await gone(button(p, '确认关闭'))
    }
    await summary.click()
    await disable.click()
    await button(p, '取消').click()
    // CHECK planning-tool-cancel-off
    assert.deepEqual(fixture.writes, [])
    await disable.click()
    await patch(p, { disabled: true })
    // CHECK planning-tool-disabled
    assert(await disable.isDisabled())
    await patch(p, { disabled: false })
    await disable.tap()
    await button(p, '确认关闭').tap()
    await p.getByText(/账号配置已保存/).waitFor()
    // CHECK planning-tool-off
    assert.deepEqual(
      fixture.writes.map((b) => b.enabled),
      [false],
    )
    assert.equal(await button(p, '应用到原会话').count(), Number(withThread))
    if (withThread) {
      await p.getByText(/可用性尚未核实/).waitFor()
      await patch(p, { receivedSteps: true })
      // CHECK planning-tool-native
      await p.getByText(/当前会话已收到原生阶段清单/).waitFor()
    }
  })

  test(origin + '遇到异常视图可重新读取，能够逐项说明不可写条件与继承值', async (t) => {
    const { p, fixture, summary } = await tools(t, withThread, { effective: false })
    await summary.click()
    const retry = button(p, '重试读取设置')
    await retry.waitFor()
    for (const dirty of [
      { revision: 'broken' },
      { pendingOperationId: 'bad' },
      { writable: 'bad' },
      { enabled: 'bad' },
      { effective: null },
    ]) {
      const original = fixture.tool
      fixture.tool = { ...original, effective: true, ...dirty }
      await Promise.all([p.waitForResponse('**/plan-tool?*'), retry.click()])
      // CHECK planning-tool-read-invalid
      await p.getByText(/无法读取配置/).waitFor()
      fixture.tool = original
    }
    Object.assign(fixture.tool, { enabled: null, effective: true })
    await retry.tap()
    // CHECK planning-tool-retry
    await p.getByText(/已开启（继承）/).waitFor()
    assert.equal(await button(p, '应用到原会话').count(), 0)
    for (const [reason, explanation] of [
      ['unsupported', '不支持此设置'],
      ['unverified', '无法核对账号配置'],
      ['profile', '独立配置生效中'],
      ['overridden', '已被其他配置覆盖'],
      [null, '当前账号仅可查看设置'],
    ]) {
      await summary.click()
      await gone(p.getByText('演示目标 · 系统账号'))
      Object.assign(fixture.tool, { writable: false, reason, revision: null })
      await summary.click()
      // CHECK planning-tool-reason
      await p.getByText(new RegExp(explanation)).waitFor()
      assert.equal(await button(p, /开启计划工具|关闭计划工具/).count(), 0)
    }
    assert.deepEqual(fixture.writes, [])
  })

  test(origin + '保存回读不一致时提示重新核对，不自动改写', async (t) => {
    const { p, fixture, summary } = await tools(t, withThread)
    fixture.stale = true
    await summary.click()
    await button(p, '关闭计划工具').click()
    await button(p, '确认关闭').click()
    // CHECK planning-tool-stale
    await p.getByText(/配置已变化，请重新核对/).waitFor()
    assert.equal(fixture.writes.length, 1)
  })

  test(origin + '核对配置的原生确认可取消，重新核对后只登记原操作', async (t) => {
    const { p, fixture, summary } = await tools(t, withThread, { pendingOperationId: waiting, enabled: null })
    await summary.tap()
    await button(p, '核对结果').tap()
    // CHECK planning-tool-manual
    await p.getByText(/未单独设置/).waitFor()
    const reviewed = button(p, '已核对配置')
    await patch(p, { disabled: true })
    assert(await reviewed.isDisabled())
    await patch(p, { disabled: false })
    p.once('dialog', (d) => d.dismiss())
    await reviewed.tap()
    // CHECK planning-tool-decline
    assert.equal(fixture.operations.length, 1)
    await summary.tap()
    await summary.tap()
    await button(p, '核对结果').waitFor()
    assert.equal(await reviewed.count(), 0)
    Object.assign(fixture.tool, { enabled: false, effective: false })
    await button(p, '核对结果').tap()
    // CHECK planning-tool-disabled-read
    await p.getByText(/当前账号配置已关闭/).waitFor()
    p.once('dialog', (d) => d.accept())
    await reviewed.click()
    await button(p, '开启计划工具').waitFor()
    // CHECK planning-tool-accept
    assert.deepEqual(
      fixture.operations.map(([method]) => method),
      ['GET', 'GET', 'GET', 'POST'],
    )
    assert.equal(fixture.writes.length, 0)
  })
}

test('应用原设置只对同目标、代次、会话和空闲状态开放，交互变化废弃预检', async (t) => {
  const { p, fixture, summary } = await tools(t)
  await summary.click()
  const apply = button(p, '应用到原会话')
  for (const [thread, scope, reason] of [
    [{ attached: false }, target, '无法核对会话'],
    [{ id: 'different' }, target, '无法核对会话'],
    [{}, { ...target, target: 'west' }, '无法核对会话'],
    [{}, { ...target, epoch: 'replacement' }, '无法核对会话'],
    [{ pendingUncertain: true }, target, '待交互请求'],
    [{ flags: ['waiting'] }, target, '待交互请求'],
    [{ blockingAttention: true }, target, '待交互请求'],
    [{ needsAttention: true }, target, '待交互请求'],
    [{ pendingCount: 1 }, target, '待交互请求'],
    [{ status: 'active' }, target, '当前轮结束'],
    [{ activeTurnId: 'turn' }, target, '当前轮结束'],
  ]) {
    await patch(p, { thread: { ...ready, ...thread }, scope })
    await p.getByText(new RegExp(reason)).waitFor()
    // CHECK planning-release-locked
    assert(await apply.isDisabled())
  }
  assert.deepEqual(fixture.reads, ['tool'])
  for (const invalid of [
    { disabled: true },
    { thread: { ...ready, goalRevision: 2 } },
    { thread: { ...ready, needsAttention: true } },
  ]) {
    await patch(p, { scope: target, thread: ready, disabled: false })
    await apply.click()
    const confirm = button(p, '确认应用')
    await confirm.waitFor()
    await patch(p, invalid)
    // CHECK planning-release-invalidate
    await gone(confirm)
  }
  assert.deepEqual(fixture.writes, [])
})

test('应用预检无效、未派发、原生拒绝和已人工核对均不得宣称已经卸载', async (t) => {
  const { p, fixture, summary } = await tools(t)
  await summary.click()
  const apply = button(p, '应用到原会话')
  const confirm = button(p, '确认应用')
  const original = { ...fixture.release }
  for (const override of [{ state: 'unavailable' }, { enabled: 'unknown' }, { pendingOperationId: 'bad' }]) {
    fixture.release = { ...original, ...override }
    await Promise.all([p.waitForResponse('**/plan-release?*'), apply.click()])
    // CHECK planning-release-invalid
    await p.getByText(/无法核对会话/).waitFor()
    assert(await confirm.isHidden())
  }
  fixture.release = original
  for (const refused of [true, false]) {
    fixture.refused = refused
    fixture.change = { state: 'rejected' }
    await apply.click()
    await confirm.click()
    // CHECK planning-release-rejected
    await p.getByText(/未能暂停订阅/).waitFor()
  }
  fixture.change = { state: 'unknown', reviewed: true }
  await apply.click()
  await confirm.click()
  // CHECK planning-release-reviewed
  await p.getByText(/已人工核对/).waitFor()
  assert.equal(fixture.writes.length, 3)
})

test('手机等待卸载期间无可写入口，恢复监控后提示计划设置可能没有生效', () =>
  workbench(async ({ page: p, open, a, versions, publish, input, lifecycleWrites }) => {
    await open()
    await input.fill('草稿')
    const update = async (waiting) => {
      Object.assign(a, {
        planReleasePending: waiting,
        attached: !waiting,
        attachNote: '',
        canSend: !waiting,
        status: 'idle',
      })
      versions.east.revision++
      publish()
    }
    await update(true)
    // CHECK planning-release-wait-note
    await p
      .getByText(/等待 Codex 卸载，随后请手动恢复会话/)
      .first()
      .waitFor({ timeout: 14000 })
    assert.equal(await input.count(), 0)
    await update(false)
    // CHECK planning-release-resumed
    await p
      .getByText(/RC 已恢复监控/)
      .first()
      .waitFor({ timeout: 14000 })
    assert.equal(await input.inputValue(), '草稿')
    assert.deepEqual(lifecycleWrites, [])
  }, phone))
