import { assert, button, component, field, test } from './harness.mjs'
import { adjust, progress, sample } from './refresh-plan-progress.mjs'

async function clock(t) {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt((await p.evaluate(() => Date.now())) + 1000)
  return p
}
const usage = (p) => p.locator('dd').allTextContents()
const readings = async (p) => (await sample(p)).reads
const visibility = (p, hidden) =>
  p.evaluate((hidden) => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: hidden })
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: hidden ? 'hidden' : 'visible',
    })
    document.dispatchEvent(new Event('visibilitychange'))
  }, hidden)
const restore = (p) => p.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
const update = (p, fields) => p.evaluate((fields) => Object.assign(sample.info.goal, fields), fields)
const finish = (p) => p.evaluate(() => window.finishRead())
const click = (p, name) => button(p, name).evaluate((el) => el.click())

test('目标计时不估算 Token，隐藏时停刷而恢复后按经过时间追平，修订与原文改变会校准', async (t) => {
  const p = await clock(t)
  await progress(p, { thread: { tokenUsage: { total: { totalTokens: 987 } } } })
  const body = p.locator('.progress-body')
  // CHECK fresh-usage-zero
  assert.match(await body.innerText(), /Codex 当前报告此目标已用 0 Token/)
  assert.match(await body.innerText(), /用时在本地递增/)
  await p.clock.runFor(2100)
  assert.deepEqual(await usage(p), ['0', '100', '2s'])
  await visibility(p, true)
  await p.clock.runFor(3000)
  await restore(p)
  await p.clock.runFor(1000)
  // CHECK fresh-usage-hidden
  assert.deepEqual([await usage(p), await readings(p)], [['0', '100', '2s'], ['goal']])
  await update(p, { tokensUsed: 27 })
  await visibility(p, false)
  await p.clock.runFor(1000)
  // CHECK fresh-usage-return
  assert.deepEqual(await usage(p), ['27', '100', '7s'])
  assert.match(await body.innerText(), /Token 仅反映用量/)
  await update(p, { revision: 'c'.repeat(64) })
  await click(p, '刷新')
  // CHECK fresh-usage-revision
  assert.deepEqual(await usage(p), ['27', '100', '0s'])
  await update(p, { revision: null })
  await click(p, '刷新')
  await p.clock.runFor(2000)
  assert.deepEqual(await usage(p), ['27', '100', '2s'])
  await update(p, { objective: '替换旧版目标' })
  await click(p, '刷新')
  // CHECK fresh-usage-objective
  assert.deepEqual(await usage(p), ['27', '100', '0s'])
  await update(p, { timeUsedSeconds: null, tokensUsed: null, tokenBudget: null })
  await click(p, '刷新')
  await p.clock.runFor(3000)
  // CHECK fresh-usage-no-time
  assert.deepEqual(await usage(p), [])
  assert.doesNotMatch(await body.innerText(), /用时在本地递增|Token 仅反映用量/)
})

test('断线恢复与前台事件合并，目标修订优先用常规读，离开后丢弃定时及事件回调', async (t) => {
  const p = await clock(t)
  await progress(p)
  await update(p, { tokensUsed: 12 })
  await restore(p)
  await visibility(p, false)
  await restore(p)
  await p.clock.runFor(499)
  assert.deepEqual(await readings(p), ['goal'])
  await p.clock.runFor(1)
  // CHECK fresh-usage-restore
  assert.deepEqual(
    [await readings(p), await usage(p)],
    [
      ['goal', 'goal'],
      ['12', '100', '0s'],
    ],
  )
  await p.evaluate(() => (sample.delay = true))
  await restore(p)
  await adjust(p, { goalRevision: 3 })
  await p.clock.runFor(500)
  // CHECK fresh-usage-priority
  assert.ok(await button(p, '刷新').isDisabled())
  assert.match(await p.locator('.progress-body').innerText(), /正在处理/)
  await finish(p)
  await restore(p)
  await p.evaluate(() => window.mountedApp.unmount())
  await restore(p)
  await visibility(p, false)
  await p.clock.runFor(1500)
  // CHECK fresh-usage-unmount
  assert.deepEqual(await readings(p), ['goal', 'goal', 'goal'])
})

test('安静更新不覆盖权限、页面或目标修订已变化的视图，短暂失败不清空原用量', async (t) => {
  const p = await clock(t)
  await progress(p, { goal: { tokensUsed: 38 } })
  const error = p.getByRole('alert')
  for (const status of [429, 503]) {
    await p.evaluate((status) => (sample.failure = status), status)
    await restore(p)
    await p.clock.runFor(500)
    // CHECK fresh-usage-failure
    assert.equal((await usage(p))[0], '38')
    assert.equal(await error.count(), 0)
  }
  await p.evaluate(() => {
    sample.failure = 0
    sample.info.hasGoals = false
    sample.info.goal.tokensUsed = 50
  })
  await restore(p)
  await p.clock.runFor(500)
  // CHECK fresh-usage-unsupported
  assert.equal((await usage(p))[0], '38')
  await p.evaluate(() => {
    sample.info.hasGoals = true
    sample.delay = true
  })
  await restore(p)
  await p.clock.runFor(500)
  // CHECK fresh-usage-free
  assert.ok(await button(p, '刷新').isEnabled())
  assert.ok(await button(p, '重新制定目标').isEnabled())
  await visibility(p, true)
  await finish(p)
  // CHECK fresh-usage-discard
  assert.equal((await usage(p))[0], '38')
  await p.evaluate(() => (sample.delay = true))
  await visibility(p, false)
  await p.clock.runFor(500)
  await adjust(p, { goalRevision: 3 })
  await finish(p)
  // CHECK fresh-usage-replaced
  assert.equal((await usage(p))[0], '38')
  await update(p, { tokensUsed: 82 })
  await p.clock.runFor(500)
  assert.equal((await usage(p))[0], '82')
  await p.evaluate(() => (sample.failure = 403))
  await restore(p)
  await p.clock.runFor(500)
  // CHECK fresh-usage-denied
  assert.match(await error.innerText(), /模拟故障/)
  assert.deepEqual(await usage(p), [])
  assert.equal((await sample(p)).changes.length, 0)
})

test('前一轮直接更替也复查活跃目标，暂停目标和首次开轮无需此类补读', async (t) => {
  const p = await clock(t)
  await progress(p)
  await adjust(p, { activeTurnId: 'one', status: 'active' })
  await p.clock.runFor(800)
  // CHECK fresh-usage-first-turn
  assert.deepEqual(await readings(p), ['goal'])
  await update(p, { tokensUsed: 12, status: 'paused' })
  await adjust(p, { activeTurnId: 'two' })
  await p.clock.runFor(800)
  // CHECK fresh-usage-turn
  assert.deepEqual([await readings(p), (await usage(p))[0]], [['goal', 'goal'], '12'])
  await adjust(p, { activeTurnId: null, status: 'idle' })
  await p.clock.runFor(800)
  // CHECK fresh-usage-paused
  assert.deepEqual(await readings(p), ['goal', 'goal'])
  await progress(p, { delay: true, thread: { activeTurnId: 'old', status: 'active' } })
  await adjust(p, { activeTurnId: null, status: 'idle' })
  await p.clock.runFor(900)
  assert.deepEqual(await readings(p), ['goal'])
  await finish(p)
  await p.clock.runFor(500)
  // CHECK fresh-usage-initial
  assert.deepEqual(await readings(p), ['goal', 'goal'])
})

test('重拟中恢复连接先保留修改，待用户取消后才重新取用量', async (t) => {
  const p = await clock(t)
  await progress(p)
  await click(p, '重新制定目标')
  await field(p, '目标内容').fill('独立草稿')
  await update(p, { tokensUsed: 49 })
  await restore(p)
  await p.clock.runFor(1200)
  // CHECK fresh-usage-edit
  assert.deepEqual([await readings(p), await field(p, '目标内容').inputValue()], [['goal'], '独立草稿'])
  await click(p, '取消')
  await p.clock.runFor(500)
  // CHECK fresh-usage-after-edit
  assert.deepEqual([await readings(p), (await usage(p))[0]], [['goal', 'goal'], '49'])
  await progress(p, { section: 'plan', empty: true })
  await restore(p)
  await p.clock.runFor(1000)
  assert.deepEqual(await readings(p), ['plan'])
  await click(p, '设置任务目标')
  await restore(p)
  await p.clock.runFor(1000)
  // CHECK fresh-usage-preview
  assert.deepEqual(await readings(p), ['plan', 'goal'])
})

test('待核对时恢复连接只记下失效，核对已确认后以原操作的回读为准', async (t) => {
  const p = await clock(t)
  await progress(p, { state: 'unknown' })
  await click(p, '重新制定目标')
  await field(p, '目标内容').fill('待确认的修改')
  await click(p, '确认替换目标')
  await restore(p)
  await p.clock.runFor(1000)
  // CHECK fresh-usage-review
  assert.deepEqual(await readings(p), ['goal'])
  assert.ok(await button(p, '核对结果').isEnabled())
  await p.evaluate(() => {
    sample.state = 'confirmed'
    sample.info.goal.tokensUsed = 15
  })
  await click(p, '核对结果')
  await p.clock.runFor(1000)
  // CHECK fresh-usage-reviewed
  assert.deepEqual([await readings(p), (await usage(p))[0]], [['goal', 'goal'], '15'])
  assert.deepEqual((await sample(p)).reviews, ['demo'])
})

test('同一文件目标重新核对后显示更新的一对用量，同时保留全文和可重拟资格', async (t) => {
  const p = await clock(t)
  const objective = '附件'.repeat(2001)
  await progress(p, { goal: { attachment: 'file', objective } })
  await p.getByText('预期结果 · 附件全文').waitFor()
  await update(p, { tokensUsed: 955, timeUsedSeconds: 2 })
  await restore(p)
  await p.clock.runFor(500)
  // CHECK fresh-usage-file
  assert.deepEqual(await usage(p), ['955', '100', '2s'])
  await click(p, '重新制定目标')
  assert.equal(await field(p, '目标内容').inputValue(), objective)
  assert.deepEqual((await sample(p)).changes, [])
})
