import { assert, button, component, field, test } from '../harness.mjs'
import { adjust, progress, sample } from '../refresh-plan-progress.mjs'

const text = '核对留白'
const padded = '\u3000核对留白 \n'
const edit = (p) => button(p, '编辑目标')
const confirm = (p) => button(p, '确认编辑目标')
const editor = (p) => field(p, '目标内容')
const enter = async (p, objective) => {
  await progress(p, { thread: { status: 'active', activeTurnId: 'current' }, goal: { objective } })
  await edit(p).click()
  await editor(p).waitFor()
}
const untouched = async (p) => {
  const { reads, controls, changes } = await sample(p)
  assert.deepEqual([reads, controls, changes], [['goal'], 0, []])
}

test('普通编辑保留带空白的原文，未改输入也可明确确认，预检后仅提交去掉首尾空白的正文', async (t) => {
  const p = await component(t)
  await enter(p, padded)
  const input = editor(p)
  const submit = confirm(p)
  // CHECK review-goal-edit-prefill
  assert.equal(await input.getAttribute('rows'), '5')
  assert.equal(await input.inputValue(), padded)
  assert.ok(await submit.isEnabled())
  assert.equal(await button(p, '确认替换目标').count(), 0)
  assert.equal(await button(p, '还原原文').count(), 0)
  assert.ok(await button(p, '填入示例').isDisabled())
  await untouched(p)
  await p.evaluate(() => {
    window.sample.gate = true
  })
  await submit.click()
  await p.waitForFunction(() => typeof window.finishControl === 'function')
  // CHECK review-goal-edit-busy
  assert.ok(await input.isDisabled())
  assert.ok(await submit.isDisabled())
  assert.equal(await input.inputValue(), padded)
  assert.equal((await sample(p)).controls, 1)
  assert.deepEqual((await sample(p)).changes, [])
  await p.evaluate(() => window.finishControl())
  await edit(p).waitFor()
  const { reads, controls, changes } = await sample(p)
  // CHECK review-goal-edit-confirm
  assert.deepEqual(changes, [
    { change: 'edit', expectedUpdatedAt: 31, expectedRevision: 'b'.repeat(64), objective: text },
  ])
  assert.deepEqual([controls, reads], [1, ['goal', 'goal']])
  assert.equal(await p.locator('.task-card .task-text').textContent(), text)
  await edit(p).click()
  assert.equal(await input.inputValue(), text)
  assert.ok(await submit.isDisabled())
})

test('普通编辑的原目标没有首尾空白，仅增加外围空白不能确认，内部空白有实际变化', async (t) => {
  const p = await component(t)
  await enter(p, text)
  const input = editor(p)
  const submit = confirm(p)
  for (const value of [text, padded, '\t核对留白\u2009', '\u3000 \n']) {
    await input.fill(value)
    // CHECK review-goal-edit-trim
    assert.equal(await input.inputValue(), value)
    assert.ok(await submit.isDisabled())
    await input.evaluate((el) => el.form.requestSubmit())
    await untouched(p)
  }
  await input.fill('\u3000核对 留白 \n')
  // CHECK review-goal-edit-inner
  assert.ok(await submit.isEnabled())
  assert.equal(await input.inputValue(), '\u3000核对 留白 \n')
  await submit.click()
  await edit(p).waitFor()
  const { controls, changes } = await sample(p)
  assert.equal(controls, 1)
  assert.deepEqual(changes, [
    { change: 'edit', expectedUpdatedAt: 31, expectedRevision: 'b'.repeat(64), objective: '核对 留白' },
  ])
})

test('同一份带空白原文从普通编辑转为空闲，取消后重新选择重拟才按原始输入锁定', async (t) => {
  const p = await component(t)
  await enter(p, padded)
  const input = editor(p)
  await adjust(p, { status: 'idle', activeTurnId: null })
  // CHECK review-goal-edit-intent
  assert.equal(await input.inputValue(), padded)
  assert.equal(await input.getAttribute('rows'), '5')
  assert.ok(await confirm(p).isEnabled())
  assert.equal(await button(p, '确认替换目标').count(), 0)
  await button(p, '取消').click()
  await button(p, '重新制定目标').click()
  // CHECK review-goal-edit-vs-redraft
  assert.equal(await input.inputValue(), padded)
  assert.equal(await input.getAttribute('rows'), '6')
  assert.ok(await button(p, '确认替换目标').isDisabled())
  assert.ok(await button(p, '还原原文').isDisabled())
  assert.equal(await confirm(p).count(), 0)
  await input.fill(text)
  assert.ok(await button(p, '确认替换目标').isEnabled())
  await untouched(p)
})
