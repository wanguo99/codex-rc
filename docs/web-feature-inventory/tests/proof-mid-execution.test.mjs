import { active, assert, button, component, fromProject, mount, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const items = Array.from({ length: 18 }, (_, i) => ({
  id: 'cd' + i,
  type: 'commandExecution',
  text: '合成指令 ' + i,
  output: '合成内容 ' + i,
  status: 'completed',
}))

test('W14 摘要行的点击、回车和空格分别打开再关闭，互不改变其他行', async (t) => {
  const p = await component(t)
  await p.evaluate(
    async (rows) =>
      window.mount('ThreadDetails.vue', {
        connected: true,
        thread: { id: 'thread', flags: [] },
        turns: [{ id: 'turn', hasActivity: true }],
        loadDetails: async () => ({ children: [], goal: null }),
        activityPage: async () => ({ items: rows, nextCursor: null }),
      }),
    items.slice(0, 2),
  )
  await button(p, '执行摘要').click()
  const rows = p.locator('.turn-activity .tool-item')
  const first = rows.first().locator('summary')
  await rows.nth(1).locator('summary').click()
  const status = () => rows.evaluateAll((groups) => groups.map((group) => group.open))
  for (const action of [() => first.click(), () => first.press('Enter'), () => first.press('Space')]) {
    await action()
    // CHECK proof-mid-summary-open
    assert.deepEqual(await status(), [true, true])
    assert.ok(await button(rows.first(), '复制输出').isVisible())
    await action()
    // CHECK proof-mid-summary-close
    assert.deepEqual(await status(), [false, true])
    assert.ok(await button(rows.nth(1), '复制输出').isVisible())
  }
})

test('W14 历史长列表内滚和长输出窗口各自滚动，详情 Esc 不触发外层处理', async (t) => {
  const p = await component(t, { viewport: { width: 580, height: 620 } })
  await p.evaluate(
    async (rows) => {
      window.escaped = 0
      window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') escaped++
      })
      await window.mount('TurnActivity.vue', {
        connected: true,
        historical: true,
        loadPage: async () => ({ items: rows, nextCursor: null }),
      })
    },
    [
      { ...items[0], output: Array.from({ length: 180 }, (_, i) => '逐行输出 ' + i).join('\n') },
      ...items.slice(1),
    ],
  )
  const list = p.locator('.turn-activity')
  await list.locator('.tool-item').last().waitFor()
  await list.hover({ position: { x: 20, y: 20 } })
  await p.mouse.wheel(0, 180)
  await p.waitForFunction(() => document.querySelector('.turn-activity').scrollTop > 0)
  // CHECK proof-mid-activity-wheel
  assert.ok(
    await list.evaluate(
      (el) => el.clientHeight <= innerHeight * 0.5 + 1 && el.scrollTop < el.scrollHeight - el.clientHeight,
    ),
  )
  assert.equal(await p.evaluate(() => window.scrollY), 0)
  const trigger = button(list, '查看输出详情').first()
  await trigger.click()
  const dialog = p.getByRole('dialog', { name: '输出详情' })
  const close = button(dialog, '关闭详情')
  await active(close)
  const old = await list.evaluate((el) => el.scrollTop)
  const top = (await close.boundingBox()).y
  await dialog.hover()
  await p.mouse.wheel(0, 450)
  await p.waitForFunction(() => document.querySelector('dialog.output-review[open]').scrollTop > 250)
  // CHECK proof-mid-review-wheel
  assert.ok(Math.abs((await close.boundingBox()).y - top) < 2)
  assert.equal(await list.evaluate((el) => el.scrollTop), old)
  assert.match(await dialog.locator('pre').innerText(), /逐行输出 179$/)
  await p.keyboard.press('Escape')
  await gone(dialog)
  await active(trigger)
  // CHECK proof-mid-review-escape
  assert.equal(await p.evaluate(() => escaped), 0)
  await p.waitForFunction(() => !document.querySelector('dialog.output-review pre'))
  assert.equal(await list.locator('.tool-item').count(), items.length)
  await mount(p, 'TurnCompletion.vue', {
    turn: { status: 'completed', durationMs: 1002, completedAt: Date.UTC(2020, 2, 3, 12, 34, 56) / 1000 },
  })
  const finished = p.locator('.turn-completion')
  await finished.hover()
  // CHECK proof-mid-completion-hover
  assert.equal(await finished.locator('time').getAttribute('datetime'), '2020-03-03T12:34:56.000Z')
  assert.equal(
    await finished.getAttribute('title'),
    await p.evaluate(() => new Date('2020-03-03T12:34:56Z').toLocaleString(undefined, { hourCycle: 'h23' })),
  )
})

test('W14 切到相同 ID 的另一目标后，旧执行输出立即消失，回到原目标需要新订阅', (t) =>
  workbench(
    async ({ page: p, controls, open, chat, showSessionList }) => {
      const { sendLiveFrame } = await fromProject('tests/live-transcript.mjs')
      await p.route('**/turns/*/activity?*', (r) => r.fulfill({ json: { items: [], nextCursor: null } }))
      const sw = chat.getByRole('switch', { name: '实时执行记录' })
      const live = (text) => ({ turnId: 'turn', items: [{ ...items[0], output: text }] })
      const turns = [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'reply', type: 'agentMessage', status: 'inProgress', text: '正文' }],
        },
      ]
      await open()
      await controls.waitForLiveSelection('east', 'shared')
      await sw.tap()
      await t.waitFor(() => assert.ok(controls.liveSelection?.activity))
      const east = controls.liveSelection.subscription
      sendLiveFrame(controls, true, turns, live('先前东侧输出'))
      await chat.getByText('先前东侧输出').waitFor()
      await showSessionList()
      await open('项目 B')
      await controls.waitForLiveSelection('west', 'shared')
      const west = controls.liveSelection.subscription
      // CHECK proof-mid-activity-switch
      assert.ok(west > east && !controls.liveSelection.activity)
      assert.equal(await sw.getAttribute('aria-checked'), 'false')
      assert.equal(await chat.getByText('先前东侧输出').count(), 0)
      await showSessionList()
      await open()
      await controls.waitForLiveSelection('east', 'shared')
      await t.waitFor(() => assert.ok(controls.liveSelection?.activity))
      assert.ok(controls.liveSelection.subscription > west)
      sendLiveFrame(controls, true, turns, live('过期帧'), east)
      sendLiveFrame(controls, true, turns, live('新东侧输出'))
      await chat.getByText('新东侧输出').waitFor()
      sendLiveFrame(controls, false, [], live('关闭前旧帧'), east)
      await tick(p)
      // CHECK proof-mid-activity-stale
      assert.equal(await chat.getByText(/过期帧|先前东侧输出|关闭前旧帧/).count(), 0)
      assert.ok(await chat.getByText('新东侧输出').isVisible())
    },
    phone,
    ({ a, b }) => {
      for (const target of [a, b]) {
        target.status = 'active'
        target.activeTurnId = 'turn'
      }
    },
  ))
