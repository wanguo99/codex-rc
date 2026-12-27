import { active, assert, button, component, fromProject, mount, patch, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const item = (id, opts = {}) => ({
  id,
  type: 'commandExecution',
  text: '命令' + id,
  status: 'completed',
  ...opts,
})
const panelProps = (p, values) =>
  p.evaluate(
    async (props) =>
      window.mount('TurnActivity.vue', {
        connected: true,
        inlineOutput: true,
        ...props,
        loadPage: async () => ({ items: props.rows ?? [], nextCursor: null }),
      }),
    values,
  )
test('W14 实时投影只保留最近 30 项，历史预览与实时前缀按字段比较', async (t) => {
  const p = await component(t)
  await panelProps(p, {
    rows: [item('a', { text: '命令a完整', output: '旧输出完整版' })],
    liveItems: [item('a', { output: '旧输出', status: 'inProgress' })],
  })
  const root = p.locator('.turn-activity')
  await root.getByText('旧输出完整版').waitFor()
  // CHECK act-merge-live
  assert.equal(await root.locator('.tool-item').count(), 1)
  assert.equal(await root.locator('.tool-state').innerText(), '执行中')
  await root.getByText('命令a完整', { exact: true }).waitFor()
  await patch(p, {
    liveItems: [item('a', { text: '修订命令', output: '新版', status: 'completed' }), item('b')],
  })
  await root.getByText('修订命令', { exact: true }).waitFor()
  assert.equal(await root.locator('.tool-state').first().innerText(), '已完成')
  await root.getByText('新版', { exact: true }).waitFor()
  for (let batch = 0; batch < 5; batch++)
    await patch(p, { liveItems: Array.from({ length: 8 }, (_, i) => item(String(batch * 8 + i))) })
  // CHECK act-live-window
  assert.equal(await root.locator('.tool-item').count(), 31)
  assert.equal(await root.getByText('命令9', { exact: true }).count(), 0)
  await root.getByText('命令10', { exact: true }).waitFor()
  await root.getByText('命令39', { exact: true }).waitFor()
  await patch(p, { liveItems: undefined })
  // CHECK act-live-clear
  assert.equal(await root.locator('.tool-item').count(), 1)
  await root.getByText('旧输出完整版').waitFor()
})
test('W14 执行快照的数量、长度、动作元数据和重连字段独立校验', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const { parseLiveTranscript } = await import('/src/liveTranscript.ts')
    const scope = { target: 'east', threadId: 't', epoch: 'e' }
    const run = (items, retryProgress = '') =>
      !!parseLiveTranscript(
        {
          type: 'transcript.live',
          schemaVersion: 2,
          targetId: 'east',
          threadId: 't',
          epoch: 'e',
          subscription: 1,
          reset: true,
          turns: [{ id: 'u', status: 'inProgress', items: [], retryProgress }],
          activity: { turnId: 'u', items },
        },
        1,
        scope,
      )
    const tool = { id: 'x', text: '', type: 'commandExecution' }
    const action = { type: 'read', text: '文'.repeat(100) }
    const fields = [
      { text: 'x'.repeat(6000) },
      { output: 'x'.repeat(6001) },
      { durationMs: 0.5 },
      { activityActions: [{ type: 'other', text: 'a' }] },
      { activityActions: Array(6).fill(action) },
      { activityActions: Array(7).fill(action) },
      { activityActions: [{ ...action, text: action.text + '文' }] },
    ]
    return [
      run(Array(8).fill(tool)),
      run(Array(9).fill(tool)),
      ...fields.map((value) => run([{ ...tool, ...value }])),
      run([], '1/5'),
      run([], 'x/y'),
      run([], '123456/1'),
    ]
  })
  // CHECK act-live-wire
  assert.deepEqual(results, [true, false, true, false, false, false, true, false, false, true, false, false])
})

test('W14 完整输出自动补读等待终态，单项失败不影响下一项，重连后重新核对', async (t) => {
  const p = await component(t)
  const preview = { truncatedOutput: true, output: '片段' }
  await p.evaluate(
    async (rows) => {
      window.reads = []
      window.activeReads = 0
      window.maxReads = 0
      window.fail = true
      await window.mount('TurnActivity.vue', {
        connected: true,
        inlineOutput: true,
        liveItems: rows,
        loadPage: async () => ({ items: [], nextCursor: null }),
        loadContent: async (id, field, offset) => {
          reads.push([id, field, offset])
          activeReads++
          maxReads = Math.max(maxReads, activeReads)
          await Promise.resolve()
          activeReads--
          if (id === 'bad' && fail) return { text: '丢弃', nextOffset: 0 }
          return offset === 0 ? { text: '完整', nextOffset: 2 } : { text: '输出' + id, nextOffset: null }
        },
      })
    },
    [
      item('wait', { ...preview, status: 'pending' }),
      item('exec', { ...preview, status: 'inProgress' }),
      item('bad', preview),
      item('good', preview),
    ],
  )
  await p.getByText('完整输出good', { exact: true }).waitFor()
  // CHECK act-observe-output
  assert.deepEqual(await p.evaluate(() => reads), [
    ['bad', 'output', 0],
    ['good', 'output', 0],
    ['good', 'output', 2],
  ])
  // CHECK act-live-output-fail
  await p.getByText(/完整输出读取失败。输出分页位置未推进。/).waitFor()
  assert.equal(await p.getByText('丢弃', { exact: true }).count(), 0)
  await patch(p, { liveItems: [item('exec', preview)] })
  await p.getByText('完整输出exec', { exact: true }).waitFor()
  // CHECK act-live-output-complete
  assert.equal(await p.evaluate(() => reads.filter((row) => row[0] === 'bad').length), 1)
  assert.equal(await p.evaluate(() => maxReads), 1)
  await patch(p, { connected: false })
  await gone(p.getByText(/完整输出读取失败/))
  await p.evaluate(() => {
    window.fail = false
  })
  await patch(p, { connected: true })
  // CHECK act-output-reconnect
  await p.getByText('完整输出bad', { exact: true }).waitFor()
  assert.deepEqual(await p.evaluate(() => reads.map((row) => row[0])), [
    'bad',
    'good',
    'good',
    'exec',
    'exec',
    'bad',
    'bad',
  ])
})

test('W14 切断连接中止原输出请求，重连后按同一项目刷新指令', async (t) => {
  const p = await component(t)
  await p.evaluate(
    async (row) => {
      window.waiters = []
      await window.mount('TurnActivity.vue', {
        connected: true,
        inlineOutput: true,
        liveItems: [row],
        loadPage: async () => ({ items: [], nextCursor: null }),
        loadContent: (id, field, offset, signal) =>
          new Promise((resolve) => waiters.push({ signal, resolve })),
      })
    },
    item('cmd', { truncatedOutput: true }),
  )
  await p.waitForFunction(() => waiters.length === 1)
  await patch(p, { connected: false })
  // CHECK act-abort-output
  assert.ok(await p.evaluate(() => waiters[0].signal.aborted))
  await patch(p, { connected: true })
  await p.waitForFunction(() => waiters.length === 2)
  await p.evaluate(() => {
    waiters[1].resolve({ text: '新结果', nextOffset: null })
    waiters[0].resolve({ text: '过期结果', nextOffset: null })
  })
  await p.getByText('新结果', { exact: true }).waitFor()
  assert.equal(await p.getByText('过期结果', { exact: true }).count(), 0)
})

test('W14 历史输出单段驻留，换项目再返回从偏移零读，空转移游标拒绝重复页', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(
    async (rows) => {
      window.pages = []
      window.reads = []
      await window.mount('TurnActivity.vue', {
        connected: true,
        historical: true,
        loadPage: async (cursor) => {
          pages.push(cursor)
          return { items: cursor ? [] : rows, nextCursor: cursor === 'p' ? 'q' : 'p' }
        },
        loadContent: (id, field, offset) =>
          new Promise((resolve) => {
            reads.push([id, field, offset])
            window.done = () => resolve({ text: '完整' + id, nextOffset: null })
          }),
      })
    },
    ['a', 'b'].map((id) => item(id, { truncatedOutput: true, output: '原文' + id })),
  )
  const complete = button(p, '查看完整输出')
  await complete.first().tap()
  // CHECK act-manual-loading
  assert.ok(await button(p, '正在读取…').isDisabled())
  assert.ok(await complete.isDisabled())
  await p.evaluate(() => done())
  await p.getByText('完整a', { exact: true }).waitFor()
  await complete.tap()
  await p.evaluate(() => done())
  // CHECK act-manual-switch
  await p.getByText('原文a', { exact: true }).waitFor()
  await p.getByText('完整b', { exact: true }).waitFor()
  assert.equal(await p.getByText('完整a', { exact: true }).count(), 0)
  await complete.tap()
  await p.evaluate(() => done())
  assert.deepEqual(await p.evaluate(() => reads), [
    ['a', 'output', 0],
    ['b', 'output', 0],
    ['a', 'output', 0],
  ])
  await button(p, '加载更早执行记录').tap()
  await button(p, '加载更早执行记录').tap()
  // CHECK act-loop
  await p.getByText('执行记录分页游标未推进。').waitFor()
  assert.deepEqual(await p.evaluate(() => pages), [null, 'p', 'q'])
})

test('W14 工作计时基于原生起点，每秒更新且卸载清除，异常值不显示', async (t) => {
  const p = await component(t)
  const start = Date.UTC(2026, 0, 2) / 1000
  await p.clock.install({ time: new Date((start + 12) * 1000) })
  await p.clock.pauseAt(new Date((start + 32) * 1000))
  await p.evaluate(() => {
    const nativeClear = window.clearInterval
    window.cleared = []
    window.clearInterval = (id) => {
      window.cleared.push(id)
      nativeClear(id)
    }
  })
  await mount(p, 'WorkingIndicator.vue', { startedAt: start })
  const clock = p.getByLabel('已运行时长')
  // CHECK act-elapsed
  assert.equal(await clock.textContent(), '32s')
  await p.clock.runFor(1000)
  assert.equal(await clock.textContent(), '33s')
  await patch(p, { startedAt: start - 3600 })
  assert.equal(await clock.textContent(), '1h 0m 33s')
  await patch(p, { startedAt: start + 50 })
  assert.equal(await clock.textContent(), '0s')
  for (const startedAt of [0, null, Number.NaN, Infinity]) {
    await patch(p, { startedAt })
    // CHECK act-unknown-start
    assert.equal(await clock.count(), 0)
    assert.equal(await p.locator('.working').innerText(), 'Codex 正在处理…')
  }
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK act-elapsed-stop
  assert.ok(await p.evaluate(() => cleared.length > 0))
})

test('W14 完成信息只看轮次终态、耗时和有效结束时间，显示本地时间及完整标题', async (t) => {
  const p = await component(t, { timezoneId: 'UTC' })
  const complete = {
    status: 'completed',
    durationMs: 1000 * 3632 + 954,
    completedAt: Date.UTC(2020, 0, 2, 9, 1) / 1000,
  }
  await mount(p, 'TurnCompletion.vue', { turn: complete })
  const result = p.locator('.turn-completion')
  // CHECK act-finished-at
  assert.match(await result.innerText(), /Worked for 1h 0m 32s\s*•\s*09:01/)
  assert.match(await result.getAttribute('title'), /2020/)
  await patch(p, { turn: { ...complete, durationMs: 0 } })
  assert.match(await result.innerText(), /Worked for 0s/)
  for (const fields of [
    { status: 'interrupted' },
    { status: 'failed' },
    { durationMs: -1 },
    { durationMs: Infinity },
    { completedAt: 0 },
    { completedAt: 1e16 },
  ]) {
    await patch(p, { turn: { ...complete, ...fields } })
    // CHECK act-no-end
    assert.equal(await result.count(), 0)
  }
})

test('W14 有原因和无原因的失败轮次分别显示，历史执行弹层互斥，明确无记录时不提供入口', () =>
  workbench(
    async ({ page: p, open, chat }) => {
      const turn = (id, opts = {}) => ({
        id,
        status: 'completed',
        hasActivity: true,
        items: [{ type: 'agentMessage', id: 'msg-' + id, text: '记录 ' + id }],
        ...opts,
      })
      const turns = [
        turn('one', { status: 'failed', failureMessage: '已处理的原因' }),
        turn('two', { status: 'failed' }),
        turn('three', { hasActivity: false }),
        turn('four'),
      ]
      await p.route('**/targets/east/threads/shared/transcript?*', (route) =>
        route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            epoch: 'east-epoch',
            nextCursor: null,
            turns,
          },
        }),
      )
      await p.route('**/turns/*/activity?*', (route) => {
        const q = new URL(route.request().url()).searchParams
        assert.equal(q.get('limit'), '30')
        assert.equal(q.get('archived'), 'false')
        return route.fulfill({ json: { items: [item('cmd')], nextCursor: null } })
      })
      await open()
      await chat.getByText('已处理的原因').waitFor()
      // CHECK act-failure
      assert.deepEqual(await chat.locator('.turn-failure').allInnerTexts(), [
        '已处理的原因',
        '本轮执行失败。',
      ])
      const toggle = button(chat, '执行记录')
      // CHECK act-availability
      assert.equal(await toggle.count(), 2)
      await toggle.nth(0).click()
      await chat.getByText('命令cmd', { exact: true }).waitFor()
      await toggle.nth(1).click()
      await chat.getByText('命令cmd', { exact: true }).waitFor()
      // CHECK act-exclusive
      assert.deepEqual(await toggle.evaluateAll((els) => els.map((el) => el.ariaExpanded)), ['false', 'true'])
      assert.equal(await chat.locator('.turn-activity').count(), 1)
      await active(toggle.nth(1))
      await toggle.nth(1).press('Space')
      await gone(chat.locator('.turn-activity'))
      await toggle.nth(0).press('Space')
      await chat.getByText('命令cmd', { exact: true }).waitFor()
      // CHECK act-space-history
      assert.equal(await toggle.nth(0).getAttribute('aria-expanded'), 'true')
    },
    { holdVersions: () => true },
  ))

test('W14 执行页基本字段检查，拒绝无标识或非字符串游标', async (t) => {
  const p = await component(t)
  const values = await p.evaluate(async () => {
    const { normalizeActivityPage } = await import('/src/types.ts')
    return [
      { items: [] },
      { items: null },
      { items: [{}] },
      { items: [{ id: 'test' }] },
      { items: [], nextCursor: 1 },
    ].map((page) => {
      try {
        return normalizeActivityPage(page).nextCursor
      } catch (e) {
        return e.message
      }
    })
  })
  // CHECK act-page-format
  assert.deepEqual(values, [null, ...Array(4).fill('执行记录格式不兼容。')])
})

test('W14 手机点按历史，实时面板只接收当前轮。空的活动轮次保留实时开关', () =>
  workbench(
    async ({ page: p, open, controls, chat, showSessionList }) => {
      const { sendLiveFrame } = await fromProject('tests/live-transcript.mjs')
      await p.route('**/targets/east/threads/shared/transcript?*', (r) =>
        r.fulfill({
          json: {
            targetId: 'east',
            epoch: 'east-epoch',
            threadId: 'shared',
            nextCursor: null,
            turns: [
              {
                id: 'earlier',
                status: 'completed',
                hasActivity: true,
                items: [{ type: 'agentMessage', text: '历史', id: 'early' }],
              },
            ],
          },
        }),
      )
      await p.route('**/turns/*/activity?*', (r) => r.fulfill({ json: { items: [], nextCursor: null } }))
      await open()
      const live = chat.getByRole('switch', { name: '实时执行记录' })
      const history = button(chat, '执行记录')
      // CHECK act-empty-active
      await live.waitFor()
      await history.tap()
      // CHECK act-history-tap
      await chat.locator('.turn-activity').waitFor()
      await history.tap()
      await gone(chat.locator('.turn-activity'))
      await live.tap()
      await controls.waitForLiveSelection('east', 'shared')
      for (let n = 0; n < 60 && !controls.liveSelection.activity; n++) await p.waitForTimeout(32)
      assert.ok(controls.liveSelection.activity)
      const turn = {
        id: 'current',
        status: 'inProgress',
        items: [{ id: 'reply', type: 'agentMessage', status: 'inProgress', text: '当前轮正文' }],
      }
      sendLiveFrame(controls, true, [turn], { turnId: 'earlier', items: [item('wrong')] })
      await chat.getByText('当前轮正文').waitFor()
      // CHECK act-other-turn
      assert.equal(await chat.getByText('命令wrong').count(), 0)
      sendLiveFrame(controls, false, [], { turnId: 'current', items: [item('correct')] })
      await chat.getByText('命令correct').waitFor()
      await showSessionList()
      for (let n = 0; n < 60 && controls.liveSelection.scope; n++) await p.waitForTimeout(32)
      // CHECK act-phone-unsubscribe
      assert.equal(controls.liveSelection.scope, null)
    },
    phone,
    ({ a }) => {
      a.status = 'active'
      a.activeTurnId = 'current'
    },
  ))

test('W14 历史变更的差异按需补读，摘要隐藏补读入口，实时面板自动补读', async (t) => {
  const p = await component(t)
  for (const layout of ['historical', 'details', 'inlineOutput']) {
    await p.evaluate(async (mode) => {
      window.reads = []
      await window.mount('TurnActivity.vue', {
        connected: true,
        [mode]: true,
        loadPage: async () => ({
          items: [
            {
              id: 'f',
              type: 'fileChange',
              text: 'example.txt',
              status: 'completed',
              truncatedOutput: true,
              output: '+节选',
            },
          ],
          nextCursor: null,
        }),
        loadContent:
          mode === 'details'
            ? undefined
            : async (id, field, offset) => {
                reads.push([id, field, offset])
                return { text: '+完整差异\n-旧行', nextOffset: null }
              },
      })
    }, layout)
    const read = button(p, '查看完整输出')
    await p.locator('.tool-item').waitFor()
    if (layout === 'details') {
      // CHECK act-detail-no-output
      assert.equal(await read.count(), 0)
      assert.deepEqual(await p.evaluate(() => reads), [])
      await p.locator('summary').click()
      await p.locator('.diff-add').getByText('+节选').waitFor()
    } else {
      if (layout === 'historical') {
        // CHECK act-read-diff
        await read.click()
      }
      // CHECK act-complete-diff
      await p.locator('.diff-add').getByText('+完整差异').waitFor()
      assert.deepEqual(await p.evaluate(() => reads), [['f', 'output', 0]])
      assert.equal(await p.locator('.tool-change-remove').innerText(), '−1')
    }
  }
})
