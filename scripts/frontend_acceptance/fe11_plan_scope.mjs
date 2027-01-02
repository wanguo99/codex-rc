// Isolated view policy. The ASGI fixture validates native input rejection separately.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { component } from '../../frontend/tests/fixtures/component.mjs'

test(
  'W19-108/112/114/117 · ' + engine + ' · live, detached, stale and historical checklist visibility',
  async (t) => {
    const page = await component(t)
    await page.evaluate(async () => {
      const { createApp, h, reactive, nextTick } = window.Vue
      const { default: TaskPlan } = await import('/src/features/tasks/TaskPlan.vue')
      const steps = [
        { step: 'Done once', status: 'completed' },
        { step: 'Keep status unknown', status: 'unrecognized' },
        { step: 'Work in progress', status: 'inProgress' },
        { step: 'Not yet', status: 'pending' },
      ]
      const props = reactive({
        thread: { attached: false, status: 'idle', id: 'shared', activeTurnId: null },
        data: { plan: { turnId: 'current', steps } },
        sort: {
          value: 'forward',
          change: (value) => {
            props.sort.value = value
          },
        },
        expansion: new Map(),
      })
      const history = { turnId: 'old', steps: [{ step: 'History only', status: 'inProgress' }] }
      window.apply = async (attached, turn, source) => {
        props.thread.attached = attached
        props.thread.status = turn ? 'active' : 'idle'
        props.thread.activeTurnId = turn
        props.data = {
          plan: source === 'history' ? null : { turnId: 'current', steps },
          lastPlan: source === 'current' ? null : history,
        }
        await nextTick()
      }
      createApp({ render: () => h(TaskPlan, { ...props }) }).mount('#app')
    })
    const live = page.locator('ol[aria-label="本轮阶段"]')
    const history = page.locator('ol[aria-label="上次阶段"]')
    const done = page.getByLabel('已完成阶段', { exact: true })
    const previous = page.getByLabel('上次已完成阶段', { exact: true })
    const current = page.locator('li[aria-current=step]')
    async function absent() {
      assert.equal(await live.count(), 0)
      assert.equal(await done.count(), 0)
      assert.equal(await current.count(), 0)
      assert.equal(await page.getByText('Done once', { exact: true }).count(), 0)
    }
    const apply = (attached, turn, source = 'current') =>
      page.evaluate((args) => window.apply(...args), [attached, turn, source])
    await absent()
    await apply(true, 'new')
    await absent()
    await apply(true, null)
    assert.ok(await live.isVisible())
    assert.equal(await current.count(), 0)
    assert.equal(await done.getAttribute('value'), '1')
    assert.equal(await done.getAttribute('max'), '4')
    assert.deepEqual(await live.locator('li small').allTextContents(), [
      '已完成',
      '未知',
      '上次进行中',
      '待开始',
    ])
    assert.deepEqual(await live.locator('li > span').allTextContents(), ['✓', '', '', ''])
    await apply(true, 'current', 'both')
    assert.ok(await live.isVisible())
    assert.ok(await history.isHidden())
    assert.equal(await history.count(), 1)
    assert.equal(await current.count(), 1)
    assert.equal(await current.getAttribute('value'), '3')
    assert.equal(await current.locator('small').innerText(), '进行中')
    assert.equal(await previous.count(), 0)
    const unknown = live.locator('li[value="2"]')
    await unknown.locator('summary').click()
    for (const sort of ['unfinished', 'reverse', 'forward']) {
      await page.getByLabel('计划阶段顺序').selectOption(sort)
      assert.equal(await unknown.locator('small').innerText(), '未知')
      assert.ok(await unknown.locator('.task-text').isHidden())
      assert.equal(await current.getAttribute('value'), '3')
      assert.equal(await done.getAttribute('value'), '1')
    }
    await apply(true, 'new', 'history')
    await absent()
    assert.ok(await history.isVisible())
    assert.ok(await history.getByText('History only', { exact: true }).isVisible())
    assert.ok(
      await page.locator('.plan-excerpt summary').getByText('History only', { exact: true }).isVisible(),
    )
    assert.equal(await previous.getAttribute('value'), '0')
    assert.equal(await previous.getAttribute('max'), '1')
    await apply(false, null, 'history')
    await absent()
    assert.ok(await history.isVisible())
    assert.equal(await previous.getAttribute('max'), '1')
  },
)
