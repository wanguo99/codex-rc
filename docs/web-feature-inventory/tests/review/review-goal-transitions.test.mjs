import { assert, button, component, field, test } from '../harness.mjs'
import { adjust, progress, sample } from '../refresh-plan-progress.mjs'

const restore = (p) => p.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
const redraft = (p) => button(p, '重新制定目标')
const replace = (p) => button(p, '确认替换目标')
const editor = (p) => field(p, '目标内容')
const current = (p) => p.getByText('待核对的目标', { exact: true })
const elapsed = (p) => p.locator('.progress-body dd').allTextContents()
const endpoint = '/api/v2/targets/example/threads/fixture'
const scope = { targetId: 'example', threadId: 'fixture', epoch: 'live' }
const fixed = async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt((await p.evaluate(() => Date.now())) + 1000)
  return p
}
const holdRead = async (p) => {
  await p.evaluate(() => (sample.delay = true))
  await restore(p)
  await p.clock.runFor(500)
  assert.equal(await p.evaluate(() => typeof window.finishRead), 'function')
  assert.ok(await redraft(p).isEnabled())
  assert.deepEqual((await sample(p)).reads, ['goal', 'goal'])
}
const hide = (p, hidden) =>
  p.evaluate((hidden) => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: hidden })
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: hidden ? 'hidden' : 'visible',
    })
    document.dispatchEvent(new Event('visibilitychange'))
  }, hidden)

for (const transition of ['转入后台', '收到新目标修订']) {
  test('静默复查在' + transition + '后收到 403，仍清除原目标，后续读成功才恢复', async (t) => {
    const p = await fixed(t)
    await progress(p, { goal: { tokensUsed: 31 } })
    await holdRead(p)
    const hidden = transition === '转入后台'
    if (hidden) await hide(p, true)
    else await adjust(p, { goalRevision: 3 })
    assert.equal((await elapsed(p))[0], '31')
    await p.evaluate(() => {
      sample.failure = 403
      window.finishRead()
    })
    // CHECK review-goal-late-denial
    assert.match(await p.getByRole('alert').innerText(), /模拟故障/)
    assert.deepEqual(await elapsed(p), [])
    assert.equal(await current(p).count(), 0)
    assert.equal(await redraft(p).count(), 0)
    assert.equal(await button(p, '创建目标').count(), 0)
    assert.deepEqual((await sample(p)).reads, ['goal', 'goal'])
    await p.evaluate(() => {
      sample.failure = 0
      sample.info.goal.tokensUsed = 57
      sample.info.goal.objective = '已重新核对'
      sample.info.goal.revision = 'd'.repeat(64)
    })
    if (hidden) {
      await p.clock.runFor(1500)
      assert.deepEqual((await sample(p)).reads, ['goal', 'goal'])
      await hide(p, false)
    }
    await p.clock.runFor(499)
    assert.deepEqual(await elapsed(p), [])
    await p.clock.runFor(1)
    // CHECK review-goal-denial-recheck
    assert.equal((await elapsed(p))[0], '57')
    assert.ok(await p.getByText('已重新核对', { exact: true }).isVisible())
    assert.deepEqual((await sample(p)).reads, ['goal', 'goal', 'goal'])
    // A quiet success leaves the prior alert in place. A revision change forces an ordinary read.
    // CHECK review-goal-denial-alert
    assert.equal(await p.getByRole('alert').count(), hidden ? 1 : 0)
    if (hidden) {
      await button(p, '刷新').evaluate((button) => button.click())
      assert.equal(await p.getByRole('alert').count(), 0)
      assert.deepEqual((await sample(p)).reads, ['goal', 'goal', 'goal', 'goal'])
    }
    assert.deepEqual((await sample(p)).changes, [])
  })
}

test('用真实详情适配器区分外层缺少目标分区和内层明确无目标', async (t) => {
  const p = await component(t)
  await progress(p, { goal: { tokensUsed: 64 } })
  await current(p).waitFor()
  const requests = []
  await p.route('**' + endpoint + '/details*', (route) => {
    const req = route.request()
    requests.push([req.method(), new URL(req.url()).search])
    const goal = requests.length === 1 ? null : { goal: null, creationModes: true }
    return route.fulfill({ json: { ...scope, thread: { id: scope.threadId }, goal } })
  })
  await p.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/apiV2.ts')
    const { bindSessionDevice } = await import('/src/api.ts')
    bindSessionDevice('synthetic-goal-device')
    const adapter = new ApiV2Adapter()
    window.received = []
    window.props.adapter.readSessionDetails = async (...args) => {
      const next = await adapter.readSessionDetails(...args)
      window.received.push([next.hasGoals, next.goal])
      return next
    }
  })
  await restore(p)
  await p.waitForFunction(() => window.received.length === 1)
  // CHECK review-goal-section-missing
  assert.deepEqual(await p.evaluate(() => window.received), [[false, null]])
  assert.ok(await current(p).isVisible())
  assert.equal((await elapsed(p))[0], '64')
  assert.ok(await redraft(p).isEnabled())
  await restore(p)
  await button(p, '创建目标').waitFor()
  // CHECK review-goal-section-empty
  assert.deepEqual(await p.evaluate(() => window.received), [
    [false, null],
    [true, null],
  ])
  assert.equal(await current(p).count(), 0)
  assert.equal(await redraft(p).count(), 0)
  assert.deepEqual(await elapsed(p), [])
  assert.ok(await p.getByText('希望 Codex 达成什么结果？', { exact: true }).isVisible())
  assert.ok(await button(p, '创建目标').isEnabled())
  assert.deepEqual(requests, [
    ['GET', '?section=goal'],
    ['GET', '?section=goal'],
  ])
  assert.deepEqual((await sample(p)).changes, [])
})

test('原目标自带首尾空白，原样锁定，裁剪为相同字句的新版能明确提交一次重拟', async (t) => {
  const p = await component(t)
  const old = '\u3000核对留白 \n'
  await progress(p, { goal: { objective: old } })
  await redraft(p).click()
  // CHECK review-goal-old-whitespace
  assert.equal(await editor(p).inputValue(), old)
  assert.ok(await replace(p).isDisabled())
  assert.ok(await button(p, '还原原文').isDisabled())
  await editor(p).fill('核对留白')
  // CHECK review-goal-trim-original
  assert.ok(await replace(p).isEnabled())
  await button(p, '还原原文').click()
  assert.equal(await editor(p).inputValue(), old)
  assert.ok(await replace(p).isDisabled())
  await editor(p).fill(' 核对留白\u3000')
  assert.ok(await replace(p).isEnabled())
  assert.deepEqual((await sample(p)).changes, [])
  await replace(p).click()
  await redraft(p).waitFor()
  const { changes, controls, reads } = await sample(p)
  // CHECK review-goal-trim-submit
  assert.deepEqual(changes, [
    {
      change: 'edit',
      expectedUpdatedAt: 31,
      expectedRevision: 'b'.repeat(64),
      replaceIfIdle: true,
      objective: '核对留白',
    },
  ])
  assert.deepEqual([controls, reads], [1, ['goal', 'goal']])
  assert.equal(await p.locator('.task-card .task-text').textContent(), '核对留白')
})

test('启动结果未知时先提示待办和执行，切换分区后按当前详情计算重拟资格', async (t) => {
  const p = await component(t)
  await progress(p, { empty: true, launch: 'unknown', data: { proposal: null } })
  await button(p, '创建目标').click()
  await editor(p).fill('核对开工状态')
  await button(p, '创建并开始').click()
  const unknown = p.getByText(/启动消息结果待核对/)
  const active = p.getByText(/会话正在执行/)
  const attention = p.getByText(/会话正在等待你的处理/)
  await unknown.waitFor()
  // CHECK review-goal-unknown-actions
  assert.equal(await redraft(p).count(), 0)
  for (const name of ['编辑目标', '暂停目标', '清除目标']) assert.ok(await button(p, name).isEnabled())
  await adjust(p, { status: 'active', activeTurnId: 'active', needsAttention: true, pendingCount: 1 })
  // CHECK review-goal-unknown-priority
  assert.ok(await attention.isVisible())
  assert.equal((await active.count()) + (await unknown.count()), 0)
  await adjust(p, { needsAttention: false, pendingCount: 0 })
  // CHECK review-goal-unknown-active
  assert.ok(await active.isVisible())
  assert.equal((await attention.count()) + (await unknown.count()), 0)
  await adjust(p, { status: 'idle', activeTurnId: null })
  await button(p, '刷新').evaluate((button) => button.click())
  // CHECK review-goal-unknown-retained
  assert.ok(await unknown.isVisible())
  assert.equal(await redraft(p).count(), 0)
  await button(p, '查看工作计划').click()
  await button(p, '查看任务目标').click()
  await redraft(p).waitFor()
  // CHECK review-goal-unknown-cleared
  assert.equal(await unknown.count(), 0)
  assert.ok(await redraft(p).isEnabled())
  assert.ok(await p.getByText(/尚未确认目标正在执行/).isVisible())
  const { changes, reviews, reads } = await sample(p)
  assert.deepEqual(changes, [{ change: 'create', creationMode: 'start', objective: '核对开工状态' }])
  assert.deepEqual(reviews, [])
  assert.deepEqual(reads, ['goal', 'goal', 'goal', 'plan', 'goal'])
})

test('重拟时区分只读、失去发送资格和解除接入，预检期间不能取消', async (t) => {
  const p = await component(t)
  await progress(p)
  await redraft(p).click()
  const warning = p.getByText(/会话状态已变化，草稿已保留/)
  const readonly = p.getByText('当前连接只可查看目标。', { exact: true })
  const text = '尚未确认的修改'
  await editor(p).fill(text)
  await p.evaluate(() => (window.props.writable = () => false))
  // CHECK review-goal-writable-only
  assert.ok(await readonly.isVisible())
  assert.ok(await replace(p).isDisabled())
  assert.equal(await warning.count(), 0)
  assert.equal(await editor(p).inputValue(), text)
  await p.evaluate(() => (window.props.writable = () => true))
  assert.ok(await replace(p).isEnabled())
  await adjust(p, { canSend: false })
  // CHECK review-goal-lost-send
  assert.ok(await warning.isVisible())
  assert.equal(await readonly.count(), 0)
  assert.ok(await replace(p).isDisabled())
  assert.equal(await editor(p).inputValue(), text)
  await adjust(p, { canSend: true })
  await p.evaluate(() => (sample.gate = true))
  await replace(p).click()
  await p.waitForFunction(() => !!window.finishControl)
  // CHECK review-goal-checking-cancel
  assert.ok(await button(p, '取消').isDisabled())
  assert.ok(await replace(p).isDisabled())
  await p.evaluate(() => {
    sample.control.thread.canSend = false
    window.finishControl()
  })
  await p.getByText(/未替换目标/).waitFor()
  assert.equal(await editor(p).inputValue(), text)
  assert.ok(await button(p, '取消').isEnabled())
  await adjust(p, { attached: false })
  // CHECK review-goal-detached-redraft
  assert.equal(await editor(p).count(), 0)
  assert.ok(await p.getByText('请先接入会话。', { exact: true }).isVisible())
  await adjust(p, { attached: true })
  await redraft(p).click()
  assert.equal(await editor(p).inputValue(), '待核对的目标')
  assert.ok(await replace(p).isDisabled())
  const { changes, controls, reads } = await sample(p)
  assert.deepEqual([changes, controls, reads], [[], 1, ['goal', 'goal']])
})

test('静默读取中开启重拟，先中止读取，再到达的 403 不能覆盖修改', async (t) => {
  const p = await fixed(t)
  await progress(p)
  await holdRead(p)
  await redraft(p).evaluate((button) => button.click())
  await editor(p).fill('正在重拟')
  // CHECK review-goal-edit-abort
  assert.equal((await sample(p)).aborted, true)
  await p.evaluate(() => {
    sample.failure = 403
    window.finishRead()
  })
  await p.clock.runFor(1000)
  // CHECK review-goal-edit-late-denial
  assert.equal(await editor(p).inputValue(), '正在重拟')
  assert.ok(await replace(p).isEnabled())
  assert.equal(await p.getByRole('alert').count(), 0)
  assert.deepEqual((await sample(p)).reads, ['goal', 'goal'])
  await p.evaluate(() => {
    sample.failure = 0
    sample.info.goal.tokensUsed = 71
  })
  await button(p, '取消').evaluate((button) => button.click())
  await p.clock.runFor(500)
  // CHECK review-goal-edit-after-abort
  assert.equal((await elapsed(p))[0], '71')
  assert.deepEqual((await sample(p)).reads, ['goal', 'goal', 'goal'])
  assert.deepEqual((await sample(p)).changes, [])
})

test('卸载任务视图同时撤销在途静默读取和一秒计时器', async (t) => {
  const p = await fixed(t)
  await p.evaluate(() => {
    const start = window.setInterval
    const stop = window.clearInterval
    window.seconds = new Set()
    window.setInterval = (fn, ms, ...args) => {
      const id = start.call(window, fn, ms, ...args)
      if (ms === 1000) window.seconds.add(id)
      return id
    }
    window.clearInterval = (id) => {
      window.seconds.delete(id)
      stop.call(window, id)
    }
  })
  await progress(p)
  await p.clock.runFor(1100)
  assert.equal(await p.evaluate(() => window.seconds.size), 1)
  assert.equal((await elapsed(p)).at(-1), '1s')
  await holdRead(p)
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK review-goal-unmount-abort
  assert.equal((await sample(p)).aborted, true)
  assert.equal(await p.evaluate(() => window.seconds.size), 0)
  await p.evaluate(() => window.finishRead())
  await restore(p)
  await hide(p, false)
  await p.clock.runFor(1500)
  assert.deepEqual((await sample(p)).reads, ['goal', 'goal'])
  assert.deepEqual((await sample(p)).changes, [])
})
