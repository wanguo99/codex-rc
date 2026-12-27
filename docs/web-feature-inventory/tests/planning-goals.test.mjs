import { assert, test, button, component, patch } from './harness.mjs'
import { phone, gone, workbench } from './workbench.mjs'

const initial = { objective: '保持原目标', status: 'active', updatedAt: 4, revision: 'b'.repeat(64) }
const mode = 'd'.repeat(32)
const thread = {
  attached: true,
  collaborationMode: 'default',
  modeRevision: mode,
  flags: [],
  goalRevision: 2,
  proposalRevision: 'c'.repeat(64),
  status: 'idle',
}
const proposal = { text: '使用方案草稿', revision: thread.proposalRevision, truncated: false }
const stage = async (p, opts = {}) => {
  await p.evaluate(
    async ({ thread, opts, proposal }) => {
      const value = { ...thread, ...opts.thread }
      window.scenario = {
        notice: [],
        refreshes: [],
        writes: [],
        checks: [],
        goals: [],
        info: { hasGoals: true, goal: opts.goal ?? null, creationModes: !!opts.choices, proposal },
        control: {
          thread: { ...value, ...opts.preflight },
          operations: opts.ops ?? [],
          settingsPermitted: opts.write !== false,
        },
        result: opts.result ?? 'confirmed',
        reply: opts.reply ?? 'confirmed',
        change: opts.changed,
      }
      const s = window.scenario
      const result = (state, id = 'synthetic') => ({ state, id, action: 'goal', goalStart: opts.launch })
      await window.mount('workspace/TaskProgress.vue', {
        section: opts.preview ? 'plan' : 'goal',
        thread: value,
        scope: { target: 'demo', epoch: 'e', threadId: 'shared' },
        current: () => true,
        writable: () => true,
        mode: { enabled: true, changing: false },
        'onUpdate:section': (value) => {
          window.props.section = value
        },
        adapter: {
          readSessionDetails: async (_, signal, section) => {
            s.refreshes.push(section)
            return structuredClone(s.info)
          },
          readCommandControl: async () => structuredClone(s.control),
          readCommand: async (_, id) => {
            s.checks.push(id)
            if (s.reply === 'different') return { state: 'confirmed', id, action: 'message' }
            if (s.reply === 'lost') throw new Error('合成回执暂不可查')
            return result(s.reply, id)
          },
        },
        async changeGoal(_, body, onId) {
          s.writes.push(body)
          onId('synthetic')
          if (s.result === 'lost') throw new Error('模拟响应中断')
          if (s.result === 'refused') {
            const { ApiError } = await import('/src/api.ts')
            throw new ApiError(
              '校验未通过',
              400,
              'synthetic',
              false,
              'VALIDATION',
              undefined,
              'before_dispatch',
              'correct',
            )
          }
          if (s.change) s.info.goal = s.change
          if (s.result === 'confirmed')
            s.info.goal = {
              ...s.info.goal,
              objective: body.objective,
              status: opts.launch ? 'active' : 'paused',
              updatedAt: 9,
            }
          return result(s.result)
        },
        async startPlan(revision, text, onId) {
          s.goals.push([revision, text])
          onId('synthetic')
          return result(s.result)
        },
        reviewGoal: (_, item) => s.notice.push(item.state),
      })
    },
    { thread, opts, proposal },
  )
}
const state = (p) => p.evaluate(() => window.scenario)
const edit = (p) => p.getByLabel('目标内容', { exact: true })
const cancel = async (p) => button(p, '取消').click()
const create = async (p) => {
  await button(p, '创建目标').click()
  await edit(p).fill('手动添加')
}

test('当前主线的双选创建在手机上可只保存暂停目标，不发送会话消息', () =>
  workbench(
    async ({ page: p, open, a, versions, input, commandWrites, settingsWrites }) => {
      const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: a.id }
      const calls = []
      await p.route('**/threads/shared/details*', (route) =>
        route.fulfill({
          json: {
            ...scope,
            thread: a,
            goal: {
              creationModes: true,
              goal: calls.length ? { objective: calls[0].objective, status: 'paused', updatedAt: 4 } : null,
            },
          },
        }),
      )
      await p.route('**/threads/shared/goal', (route) => {
        const body = route.request().postDataJSON()
        calls.push(body)
        return route.fulfill({
          json: {
            ...scope,
            operationId: body.operationId,
            action: 'goal',
            state: 'confirmed',
            reviewed: false,
            updatedAt: 2,
          },
        })
      })
      await open()
      await input.fill('保留我的聊天草稿')
      await button(p, '当前会话更多操作').tap()
      await button(p.locator('.interactions'), '任务目标').tap()
      await create(p)
      await button(p, '仅创建目标').tap()
      await p.getByText('已暂停', { exact: true }).waitFor()
      // CHECK planning-manual-paused
      assert.deepEqual(
        calls.map(({ change, creationMode, objective }) => [change, creationMode, objective]),
        [['create', 'paused', '手动添加']],
      )
      await button(p, '关闭任务目标').tap()
      assert.equal(await input.inputValue(), '保留我的聊天草稿')
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(settingsWrites, [])
    },
    phone,
    (ctx) => {
      ctx.a.modeRevision = mode
      ctx.a.collaborationMode = 'default'
    },
  ))

test('状态字典、模式限制、消息执行与只读连接分别展示，四行以内短目标不出现展开按钮', async (t) => {
  const p = await component(t)
  await stage(p, { goal: initial })
  for (const [status, label] of [
    ['blocked', '受阻'],
    ['complete', '已完成'],
    ['usageLimited', '用量受限'],
    ['budgetLimited', '预算受限'],
    ['future', 'future'],
    [null, '状态未知'],
  ]) {
    await stage(p, { goal: { ...initial, status } })
    // CHECK planning-goal-status
    await p.getByText(label, { exact: true }).waitFor()
    assert.equal(await button(p, '恢复目标').count(), 0)
    assert.equal(await button(p, '暂停目标').count(), 0)
    assert.equal(await button(p, '展开完整目标').count(), 0)
  }
  await stage(p, { thread: { collaborationMode: 'plan' }, goal: { ...initial, status: 'paused' } })
  // CHECK planning-resume-mode
  await p.getByText(/退出 Plan 模式后可恢复/).waitFor()
  assert.equal(await button(p, '恢复目标').count(), 0)
  await stage(p, { goal: { ...initial, objective: '一\n二\n三\n四\n五' } })
  // CHECK planning-long-lines
  await button(p, '展开完整目标').waitFor()
  for (const [update, label] of [
    [{}, '当前会话空闲'],
    [{ status: 'active', activeTurnId: 'task' }, '会话正在执行'],
    [{ needsAttention: true }, '会话正在等待你的处理'],
    [{ status: 'systemError' }, '正在核对会话执行状态'],
  ]) {
    await patch(p, { thread: { ...thread, ...update } })
    // CHECK planning-execution
    await p.getByText(new RegExp(label)).waitFor()
  }
  await p.evaluate(() => (window.props.writable = () => false))
  // CHECK planning-goal-read-only
  await p.getByText(/当前连接只可查看目标/).waitFor()
  assert.equal(await button(p, '编辑目标').count(), 0)
})

test('手动创建、修改、暂停、恢复和清除都有独立取消路径，目标示例仅能填入空白编辑框', async (t) => {
  const p = await component(t, phone)
  for (const [name, opts] of [
    ['创建目标', {}],
    ['创建目标', { choices: true }],
    ['编辑目标', { goal: initial }],
    ['暂停目标', { goal: initial }],
    ['恢复目标', { goal: { ...initial, status: 'paused' } }],
    ['清除目标', { goal: initial }],
  ]) {
    await stage(p, opts)
    await button(p, name).tap()
    if (name === '编辑目标') {
      assert(await button(p, '填入示例').isDisabled())
      await edit(p).fill('')
      await button(p, '填入示例').tap()
      // CHECK planning-edit-example
      assert.match(await edit(p).inputValue(), /手机登录/)
      await edit(p).press('Enter')
      assert((await edit(p).inputValue()).includes('\n'))
      // CHECK planning-newline
      assert.equal((await state(p)).writes.length, 0)
    }
    // CHECK planning-cancel
    await cancel(p)
    await button(p, name).waitFor()
    assert.equal((await state(p)).writes.length, 0)
  }
})

test('双选创建时阻止默认表单提交，待处理、执行中和无模式版本仍允许手动仅创建', async (t) => {
  const p = await component(t)
  for (const [patch, block] of [
    [{ pendingCount: 1 }, '请先处理待交互请求'],
    [{ flags: ['busy'] }, '请先处理待交互请求'],
    [{ status: 'active', activeTurnId: 'turn' }, '请等会话空闲'],
    [{ modeRevision: null }, '会话模式待核对'],
  ]) {
    await stage(p, { choices: true, thread: patch })
    await create(p)
    await p.getByText(new RegExp(block)).waitFor()
    // CHECK planning-launch-block
    assert(await button(p, '仅创建目标').isEnabled())
    assert(await button(p, '创建并开始').isDisabled())
    await p.locator('form').evaluate((el) => el.requestSubmit())
    // CHECK planning-no-default
    assert.equal((await state(p)).writes.length, 0)
  }
})

test('手动开工读回最新权限、操作和会话模式，遇到变化不发写请求', async (t) => {
  const p = await component(t)
  for (const [opts, reason] of [
    [{ preflight: { status: 'active' } }, '会话状态已变化'],
    [{ preflight: { modeRevision: 'f'.repeat(32) } }, '会话状态已变化'],
    [{ preflight: { flags: ['occupied'] } }, '会话状态已变化'],
    [{ preflight: { collaborationMode: 'plan' } }, '请先退出 Plan'],
    [{ write: false }, '目标暂不可修改'],
    [{ preflight: { attached: false } }, '目标暂不可修改'],
    [{ ops: [{ action: 'message', state: 'unknown' }] }, '目标暂不可修改'],
  ]) {
    await stage(p, { choices: true, ...opts })
    await create(p)
    await button(p, '创建并开始').click()
    // CHECK planning-preflight
    await p
      .getByRole('alert')
      .filter({ hasText: new RegExp(reason) })
      .waitFor()
    assert.equal((await state(p)).writes.length, 0)
    assert.equal(await edit(p).inputValue(), '手动添加')
  }
})

test('目标修改发出前发现已有不确定操作，只读原操作，拒绝不相符和丢失的回执', async (t) => {
  const p = await component(t)
  await stage(p, {
    goal: initial,
    ops: [{ id: 'prior', action: 'goal', state: 'unknown' }],
    reply: 'different',
  })
  await button(p, '清除目标').click()
  await button(p, '确认清除目标').click()
  // CHECK planning-prior
  await p.getByText('prior', { exact: true }).waitFor()
  await button(p, '核对结果').click()
  // CHECK planning-bad-receipt
  await p.getByText('操作记录范围不匹配。').waitFor()
  await p.evaluate(() => (window.scenario.reply = 'lost'))
  await button(p, '核对结果').click()
  // CHECK planning-missing-receipt
  await p.getByText('合成回执暂不可查').waitFor()
  await p.evaluate(() => (window.scenario.reply = 'rejected'))
  await button(p, '核对结果').click()
  // CHECK planning-rejected
  await p.getByText(/目标操作未执行/).waitFor()
  const s = await state(p)
  assert.deepEqual(s.checks, ['prior', 'prior', 'prior'])
  assert.deepEqual(s.writes, [])
})

test('手动确认前明确校验失败与已派发后结果不明分流，未知回执不重放', async (t) => {
  const p = await component(t)
  await stage(p, { result: 'refused' })
  await create(p)
  await button(p, '确认创建目标').click()
  // CHECK planning-before
  await p.getByRole('alert').filter({ hasText: '校验未通过' }).waitFor()
  assert.equal(await edit(p).inputValue(), '手动添加')
  assert.equal(await button(p, '核对结果').count(), 0)
  await stage(p, { result: 'lost', reply: 'unknown' })
  await create(p)
  await button(p, '确认创建目标').click()
  await button(p, '核对结果').click()
  // CHECK planning-after
  await p.getByText(/结果待核对/).waitFor()
  const s = await state(p)
  assert.equal(s.writes.length, 1)
  assert.deepEqual(s.checks, ['synthetic'])
})

test('目标已更新的被拒编辑保留为独立草稿，可用触屏、鼠标和键盘查阅', async (t) => {
  const p = await component(t, phone)
  const changed = { ...initial, updatedAt: 5, revision: 'e'.repeat(64), objective: '同伴新目标' }
  await stage(p, { goal: initial, result: 'rejected', changed })
  await button(p, '编辑目标').tap()
  await edit(p).fill('本次未保存')
  await button(p, '确认编辑目标').tap()
  // CHECK planning-replaced
  await p.getByText('同伴新目标', { exact: true }).waitFor()
  const summary = p.getByText('之前编辑的目标草稿')
  const draft = p.getByText('本次未保存')
  for (const key of ['click', 'tap', 'Space', 'Enter']) {
    const flip = () => (['click', 'tap'].includes(key) ? summary[key]() : summary.press(key))
    await flip()
    // CHECK planning-saved-draft
    await draft.waitFor()
    await flip()
    await gone(draft)
  }
  await button(p, '编辑目标').click()
  assert.equal(await edit(p).inputValue(), '同伴新目标')
  assert.equal((await state(p)).writes.length, 1)
})

test('方案预览独立核对目标、版本、模式和交互，失效时不允许创建或启动', async (t) => {
  const p = await component(t)
  await stage(p, { choices: true, preview: true })
  await button(p, '设置任务目标').click()
  const field = edit(p)
  await field.fill('我保存的目标修改')
  for (const [override, label] of [
    [{ goalRevision: 3 }, '目标已变化'],
    [{ proposalPending: true }, '方案正在更新'],
    [{ proposalRevision: 'd'.repeat(64) }, '方案正在更新'],
    [{ collaborationMode: null }, '当前模式待核对'],
    [{ needsAttention: true }, '请先处理会话中的待交互请求'],
    [{ activeTurnId: 'other' }, '请等当前轮结束'],
  ]) {
    await patch(p, { thread: { ...thread, ...override } })
    await p.getByText(new RegExp(label)).waitFor()
    // CHECK planning-preview-block
    assert((await button(p, '仅创建目标').isDisabled()) && (await button(p, '创建并开始').isDisabled()))
    assert.equal(await field.inputValue(), '我保存的目标修改')
  }
  await patch(p, { thread, mode: { enabled: false, changing: false } })
  // CHECK planning-not-allowed
  await p.getByText(/暂时无法开始，请核对会话状态/).waitFor()
  await p.evaluate(
    () => (window.scenario.info.goal = { objective: '新建在先', status: 'active', updatedAt: 6 }),
  )
  await button(p, '刷新').click()
  // CHECK planning-preview-replaced
  await p.getByText(/已有任务目标/).waitFor()
  await p.getByText('之前编辑的目标草稿').click()
  await p.getByText('我保存的目标修改').waitFor()
  assert.deepEqual((await state(p)).goals, [])
})

test('目标再次变化后不沿用前一个目标的开工回执提示', async (t) => {
  const p = await component(t)
  await stage(p, { choices: true, launch: 'sent' })
  await create(p)
  await button(p, '创建并开始').click()
  await p.getByText(/已发送一次启动消息/).waitFor()
  await p.evaluate(() => (window.scenario.info.goal.objective = '第三方更改'))
  await button(p, '刷新').click()
  await p.getByText('第三方更改', { exact: true }).waitFor()
  // CHECK planning-reset-launch
  await p.getByText(/尚未确认目标正在执行/).waitFor()
})
