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
  await page.waitForFunction(() => task.reads.length >= 2)
  const sections = () => page.evaluate(() => task.reads.map((read) => read.section))
  assert.deepEqual(await sections(), ['plan', 'goal'])
  await page.evaluate(() => task.resolve(1, { hasGoals: true }))
  await page.getByRole('button', { name: '查看工作计划' }).click()
  await page.waitForFunction(() => task.reads.length >= 3)
  assert.deepEqual(await sections(), ['plan', 'goal', 'plan'])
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

test('W19-023/027/035 the focused plan resizes at its lower left corner and Home restores defaults', async (t) => {
  const page = await panel(t)
  await page.evaluate(() => task.resolve(0, {}))
  const dialog = page.getByRole('dialog', { name: '工作计划' })
  assert.ok(await dialog.evaluate((el) => el === document.activeElement))
  assert.equal(await dialog.getAttribute('tabindex'), '0')
  assert.equal(
    await dialog.getAttribute('aria-description'),
    '拖动标题栏移动浮窗。聚焦浮窗时可用方向键移动，拖动左下角或按 Shift 加方向键调整大小，Home 键复位。',
  )
  const geometry = () =>
    dialog.evaluate((el) => [el.offsetLeft + el.offsetWidth, el.offsetTop, el.offsetWidth, el.offsetHeight])
  const initial = await geometry()
  const [right, top, width, height] = initial
  for (const [key, w, h] of [
    ['ArrowLeft', width + 24, height],
    ['ArrowUp', width + 24, height - 24],
    ['ArrowRight', width, height - 24],
    ['ArrowDown', width, height],
  ]) {
    await page.keyboard.press('Shift+' + key)
    assert.deepEqual(await geometry(), [right, top, w, h])
    assert.deepEqual(await page.evaluate(() => JSON.parse(localStorage.getItem('rc.planSize'))), [w, h])
  }
  await page.keyboard.press('ArrowLeft')
  assert.deepEqual(await geometry(), [right - 24, top, width, height])
  await page.keyboard.press('Shift+ArrowDown')
  assert.deepEqual(await geometry(), [right - 24, top, width, height + 24])
  await page.keyboard.press('Home')
  assert.deepEqual(await geometry(), initial)
  assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
})

test('W19-031–035/492–494/496–498/500–502/504–510 plan movements still consume the original shortcuts', async (t) => {
  const page = await panel(t)
  await page.evaluate(() => task.resolve(0, {}))
  const dialog = page.getByRole('dialog', { name: '工作计划' })
  const initial = await dialog.evaluate((el) => [
    el.offsetLeft,
    el.offsetTop,
    el.offsetWidth,
    el.offsetHeight,
  ])
  const [x, y, width, height] = initial
  async function press(modifier, key, expected) {
    await dialog.evaluate((el, modifier) => {
      task.key = undefined
      el.addEventListener('keydown', function capture(e) {
        if (e.key === modifier) return
        task.key = [e.key, e.defaultPrevented, !modifier || e.getModifierState(modifier)]
        el.removeEventListener('keydown', capture)
      })
    }, modifier)
    await page.keyboard.press(modifier ? modifier + '+' + key : key)
    const state = await dialog.evaluate((el) => [
      task.key,
      el === document.activeElement,
      [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight],
    ])
    assert.deepEqual(state, [[key, true, true], true, expected])
    if (key === 'Home')
      assert.deepEqual(
        await dialog.evaluate((el) =>
          ['--plan-x', '--plan-y'].map((key) => getComputedStyle(el).getPropertyValue(key)),
        ),
        ['', ''],
      )
  }
  for (const modifier of ['', 'Control', 'Alt', 'Meta']) {
    await press(modifier, 'ArrowLeft', [x - 24, y, width, height])
    await press(modifier, 'ArrowUp', [x - 24, y - 24, width, height])
    await press(modifier, 'ArrowRight', [x, y - 24, width, height])
    await press(modifier, 'ArrowDown', initial)
    await press(modifier, 'ArrowLeft', [x - 24, y, width, height])
    await press(modifier, 'Home', initial)
  }
  await press('Shift', 'ArrowLeft', [x - 24, y, width + 24, height])
  await press('Shift', 'Home', initial)
  assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
})

test('W19-109/112 the current excerpt wraps only when opened and a folded step follows its number', async (t) => {
  const page = await panel(t)
  page.setDefaultTimeout(5000)
  await page.evaluate(async () => {
    await import('/src/style.css')
  })
  const plan = stages()
  const text = '本轮需要检查的阶段内容'.repeat(18)
  plan.steps[2].step = text
  await page.evaluate(
    async (data) => {
      await task.update({ activeTurnId: 'turn', status: 'active' })
      await task.resolve(task.reads.length - 1, data)
    },
    { plan, lastPlan: stages('other') },
  )
  const summary = page.locator('.plan-excerpt summary')
  const lines = () =>
    summary.locator('.task-text').evaluate((el) => {
      const height = el.getBoundingClientRect().height
      const line = parseFloat(getComputedStyle(el).lineHeight)
      return [el.textContent, height <= Math.ceil(line), el.scrollWidth > el.clientWidth]
    })
  assert.deepEqual(await lines(), [text, true, true])
  await summary.click()
  assert.deepEqual(await lines(), [text, false, false])
  await summary.click()
  assert.deepEqual(await lines(), [text, true, true])
  const rows = page.getByLabel('本轮阶段').locator('li')
  const current = rows.filter({ has: page.getByText('阶段 3', { exact: true }) })
  await current.locator('summary').click()
  await page.getByText('上次阶段', { exact: true }).click()
  const ordered = () =>
    rows.evaluateAll((list) => list.map((r) => [r.value, r.querySelector('details').open]))
  assert.deepEqual(await ordered(), [
    [4, true],
    [3, false],
    [2, true],
    [1, true],
  ])
  await page.getByLabel('计划阶段顺序').selectOption('forward')
  assert.deepEqual(await ordered(), [
    [1, true],
    [2, true],
    [3, false],
    [4, true],
  ])
  assert.equal(await current.getAttribute('aria-current'), 'step')
  assert.ok(await current.locator('p').isHidden())
  assert.ok(await page.getByLabel('上次阶段').locator('li[value="3"] p').isVisible())
  await current.locator('summary').click()
  assert.equal(await current.locator('p').innerText(), text)
})

for (const handle of ['.plan-grip', '.dialog-header h2']) {
  test('W19-035 Home ends an active pointer gesture on ' + handle, async (t) => {
    const page = await panel(t)
    await page.evaluate(() => task.resolve(0, {}))
    const dialog = page.getByRole('dialog', { name: '工作计划' })
    const initial = await dialog.boundingBox()
    await page.keyboard.press('Shift+ArrowDown')
    const start = await dialog.locator(handle).boundingBox()
    const x = start.x + start.width / 2
    const y = start.y + start.height / 2
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x - 30, y + 15)
    assert.notEqual((await dialog.boundingBox()).x, initial.x)
    await page.keyboard.press('Home')
    assert.deepEqual(await dialog.boundingBox(), initial)
    await page.mouse.move(x - 55, y + 25)
    await page.mouse.up()
    assert.deepEqual(await dialog.boundingBox(), initial)
    assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
    assert.deepEqual(await page.evaluate(() => task.writes), [])
  })
}

test('W19-035 Home supersedes a pending keyboard resize in the same frame', async (t) => {
  const page = await panel(t)
  await page.evaluate(() => task.resolve(0, {}))
  const dialog = page.getByRole('dialog', { name: '工作计划' })
  const initial = await dialog.boundingBox()
  await dialog.evaluate((el) => {
    for (const key of ['ArrowDown', 'Home'])
      el.dispatchEvent(new KeyboardEvent('keydown', { key, shiftKey: key !== 'Home', bubbles: true }))
  })
  assert.deepEqual(await dialog.boundingBox(), initial)
  assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
})
