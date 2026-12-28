import assert from 'node:assert/strict'
import { test } from 'node:test'
import { panel } from './panel.mjs'

function stages(turnId = 'turn') {
  return {
    turnId,
    steps: [
      { step: '先核对', status: 'completed' },
      { step: '再验证', status: 'pending' },
      { step: '当前工作', status: 'inProgress' },
      { step: '最后验收', status: 'pending' },
    ],
  }
}

test('W19-051/053/054/105/106/107 reattach with simultaneous revisions requests one snapshot', async (t) => {
  const page = await panel(t)
  const result = await page.evaluate(async (plan) => {
    const { reads, update, resolve } = task
    await update({ attached: false })
    await update({ attached: true, planRevision: 2, proposalRevision: 'new', proposalPending: true })
    await resolve(reads.length - 1, { plan })
    await resolve(1, { lastPlan: { ...plan, turnId: 'old' } })
    await task.reject(0, '过期的错误')
    return reads.map(({ section, signal }) => [section, signal.aborted])
  }, stages())
  assert.deepEqual(result, [
    ['plan', true],
    ['plan', true],
    ['plan', false],
  ])
  assert.equal(await page.getByLabel('本轮阶段').count(), 1)
  assert.equal(await page.getByLabel('上次阶段').count(), 0)
  assert.equal(await page.getByRole('alert').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-051/052/053/057 no old task error survives detachment of an unreadable goal', async (t) => {
  const page = await panel(t, { section: 'goal' })
  await page.evaluate(() => task.reject(0, '上次查询失败'))
  assert.equal(await page.getByRole('alert').innerText(), '上次查询失败')
  await page.evaluate(() => task.update({ attached: false }))
  assert.equal(await page.getByRole('alert').count(), 0)
  assert.equal(await page.getByRole('status').innerText(), '请先接入会话。')
  await page.evaluate(() => task.update({ attached: true }))
  assert.deepEqual(
    await page.evaluate(async () => {
      task.app.unmount()
      await task.resolve(1, { hasGoals: true })
      return [task.reads.at(-1).signal.aborted, task.writes, document.querySelector('#app').innerHTML]
    }),
    [true, [], ''],
  )
})

test('W19-043/051/052/105/106/107 preview, denied and late plan reads cannot populate a panel', async (t) => {
  const page = await panel(t, { preview: true })
  await page.evaluate(() => task.update({ proposalPending: true, planRevision: 2 }))
  assert.equal(await page.evaluate(() => task.reads.length), 0)
  await page.evaluate(async (plan) => {
    task.props.preview = false
    await task.update({ planRevision: 3 })
    task.revoke()
    await task.resolve(0, { plan })
  }, stages())
  assert.equal(await page.getByLabel('本轮阶段').count(), 0)
  assert.equal(await page.getByRole('alert').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-108/109/110/112/114/115/117/641/642/646 sorted stages retain native numbers and turn isolation', async (t) => {
  const page = await panel(t)
  await page.evaluate(async (plan) => {
    await task.update({ activeTurnId: 'turn', status: 'active' })
    await task.resolve(0, { plan, lastPlan: { ...plan, turnId: 'past' } })
  }, stages())
  const rows = (label) =>
    page
      .getByLabel(label)
      .locator('li')
      .evaluateAll((items) => items.map((item) => item.value))
  assert.deepEqual(await rows('本轮阶段'), [4, 3, 2, 1])
  const order = page.getByLabel('计划阶段顺序')
  await order.selectOption('unfinished')
  assert.deepEqual(await rows('本轮阶段'), [3, 2, 4, 1])
  assert.deepEqual(await rows('上次阶段'), [3, 2, 4, 1])
  assert.equal(await page.locator('[aria-current="step"]').getAttribute('value'), '3')
  assert.equal(await page.getByLabel('已完成阶段').getAttribute('value'), '1')
  await order.selectOption('forward')
  assert.deepEqual(await rows('本轮阶段'), [1, 2, 3, 4])
  await page.getByText('全部阶段', { exact: true }).click()
  await page.locator('.plan-steps details:not([open])').first().waitFor({ state: 'attached' })
  await page.evaluate(() => task.update({ activeTurnId: 'new', planRevision: 5 }))
  assert.equal(await page.getByLabel('已完成阶段').count(), 0)
  assert.equal(await page.getByLabel('本轮阶段').count(), 0)
  assert.deepEqual(await rows('上次阶段'), [1, 2, 3, 4])
  await page.evaluate((plan) => task.resolve(1, { plan }), stages('new'))
  assert.equal(await page.getByLabel('本轮阶段').isVisible(), true)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-043/046/105/116/117 empty snapshots and unrecognized statuses never manufacture progress', async (t) => {
  const page = await panel(t, { attached: false })
  await page.evaluate(() => task.resolve(0, {}))
  assert.ok(await page.getByText('暂无已保存的阶段记录。').isVisible())
  assert.equal(await page.getByRole('button', { name: '生成计划' }).count(), 0)
  await page.evaluate(async () => {
    await task.update({ attached: true })
    await task.resolve(1, {})
  })
  assert.ok(await page.getByText('还没有方案').isVisible())
  assert.equal(await page.locator('progress').count(), 0)
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await page.evaluate(() =>
    task.resolve(2, { plan: { turnId: 'turn', steps: [{ step: '等待确认', status: 'unknown' }] } }),
  )
  assert.equal(await page.getByLabel('已完成阶段').getAttribute('value'), '0')
  assert.equal(await page.locator('[aria-current="step"]').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-055/638/639/641 restore the selected panel once, ignoring an older visit to the same section', async (t) => {
  const page = await panel(t)
  const result = await page.evaluate(async (plan) => {
    const { props, reads, resolve } = task
    const { nextTick } = window.Vue
    await resolve(0, { plan })
    const positions = []
    const settle = async () => {
      await nextTick()
      await nextTick()
      await nextTick()
    }
    await settle()
    const move = async (name) => {
      props.section = name
      await settle()
      const node = document.querySelector('.progress-body')
      node.scrollTo = (_, y) => positions.push([name, y])
      return document.activeElement?.textContent
    }
    const headings = [await move('goal'), await move('plan'), await move('goal')]
    await resolve(3, { hasGoals: true })
    await settle()
    await resolve(2, { plan })
    await resolve(1, { hasGoals: true })
    await settle()
    return { positions, headings, aborted: reads.map((r) => r.signal.aborted), writes: task.writes }
  }, stages())
  assert.deepEqual(result.aborted, [false, true, true, false])
  assert.deepEqual(result.positions, [['goal', 0]])
  assert.deepEqual(result.headings, ['任务目标', '工作计划', '任务目标'])
  assert.deepEqual(result.writes, [])
})

test('W19-052/055/640/641/642 plan disclosure and position survive a round trip to the goal sheet', async (t) => {
  const page = await panel(t)
  const data = { plan: stages(), lastPlan: stages('past') }
  await page.evaluate((data) => task.resolve(0, data), data)
  const nested = page.locator('.plan-steps li details')
  assert.equal(await nested.count(), 8)
  await nested.first().locator('summary').click()
  await page.getByText('全部阶段', { exact: true }).click()
  await page.getByText('上次阶段', { exact: true }).click()
  await nested.last().locator('summary').click()
  const window = page.getByRole('dialog', { name: '工作计划' })
  await window.focus()
  await window.press('ArrowDown')
  const y = () => window.evaluate((el) => el.parentElement.style.getPropertyValue('--plan-y'))
  const moved = await y()
  assert.match(moved, /px$/)
  await page.getByRole('button', { name: '创建或执行' }).click()
  await page.evaluate(() => task.resolve(1, { hasGoals: true }))
  await page.getByRole('button', { name: '查看工作计划' }).click()
  await page.evaluate((data) => task.resolve(2, data), data)
  assert.deepEqual(
    await page.locator('.plan-steps > details').evaluateAll((nodes) => nodes.map((node) => node.open)),
    [false, true],
  )
  assert.deepEqual(await nested.evaluateAll((nodes) => nodes.map((node) => node.open)), [
    false,
    true,
    true,
    true,
    true,
    true,
    true,
    false,
  ])
  assert.equal(await y(), moved)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-043/047/053/055 switching sections and detaching together makes one history-only read', async (t) => {
  const page = await panel(t, { section: 'goal' })
  const calls = await page.evaluate(async (lastPlan) => {
    const { props, update, resolve, reads } = task
    await resolve(0, { hasGoals: true })
    props.section = 'plan'
    await update({ attached: false, planRevision: 2 })
    await resolve(reads.length - 1, { lastPlan })
    return reads.map(({ section, signal }) => [section, signal.aborted])
  }, stages('past'))
  assert.deepEqual(calls, [
    ['goal', false],
    ['plan', false],
  ])
  assert.equal(await page.getByLabel('上次阶段').locator('li').count(), 4)
  assert.equal(await page.getByRole('button', { name: '生成计划' }).count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-027/029/030 a title drag owns native selection only until the pointer is released', async (t) => {
  const page = await panel(t)
  await page.evaluate((plan) => task.resolve(0, { plan }), stages())
  const dialog = page.locator('.plan-window')
  const title = dialog.locator('.task-title h2')
  await title.waitFor()
  const wouldDrag = (target) =>
    target.evaluate((el) => el.dispatchEvent(new Event('dragstart', { bubbles: true, cancelable: true })))
  const body = dialog.locator('.dialog-body')
  assert.equal(await wouldDrag(body), true)
  const origin = await dialog.boundingBox()
  const { x, y } = await title.boundingBox()
  await page.mouse.move(x + 6, y + 6)
  await page.mouse.down()
  const enabled = await wouldDrag(title)
  await page.mouse.move(x - 85, y + 24)
  await page.mouse.up()
  assert.equal(enabled, false)
  assert.ok((await dialog.boundingBox()).x < origin.x - 70)
  assert.equal(await wouldDrag(body), true)
  assert.equal(await wouldDrag(title), true)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})
