import { assert, button, component, focused, mount, patch, test } from '../harness.mjs'
import { gone, phone } from '../workbench.mjs'

test('手机历史轮开关在加载中收起时中止读取并恢复焦点，再次点开只显示新结果', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    const { ref, markRaw } = Vue
    const root = document.getElementById('app')
    root.classList.add('chat')
    Object.assign(root.style, { display: 'flex', flexDirection: 'column', width: '100vw', height: '100dvh' })
    const transcript = {
      turns: ['old', 'now'].map((id) => ({
        id,
        status: 'completed',
        hasActivity: true,
        items: [{ id: 'reply', type: 'agentMessage', text: id + '示例' }],
      })),
      nextCursor: null,
    }
    window.positions = []
    window.pages = []
    const reader = markRaw({
      transcript: ref(transcript),
      chat: ref(null),
      content: ref(null),
      error: ref(''),
      busy: ref(false),
      gaps: ref(new Map()),
      extraPins: ref(new Set()),
      following: ref(true),
      progress: ref(),
      showLatest: ref(false),
      historyLimited: ref(false),
      positionNode: (el, y) => window.positions.push([el.isConnected, y, el.getBoundingClientRect().top]),
      intent: () => {},
      scroll: () => {},
    })
    window.following = reader.following
    await window.mount('workspace/WorkspaceTranscript.vue', {
      reader,
      scope: { target: 'demo', threadId: 'fixture', epoch: 'one' },
      archived: false,
      connected: true,
      showExecution: false,
      liveActivity: null,
      renderAllMessages: true,
      messageMatch: null,
      outgoing: [],
      activityLoader: (_, turn) => (cursor, signal) =>
        new Promise((done) => window.pages.push({ turn, cursor, signal, done })),
      itemLoader: () => undefined,
      contentLoader: () => undefined,
      updateExpandedText: () => {},
    })
  })
  const toggle = button(p, '执行记录')
  const requests = () =>
    p.evaluate(() => window.pages.map(({ turn, cursor, signal }) => [turn, cursor, signal.aborted]))
  await toggle.tap()
  await p.getByText('正在加载执行记录…').waitFor()
  // CHECK path-mid-history-pending
  assert.deepEqual(await requests(), [['old', null, false]])
  assert.equal(await p.evaluate(() => window.following.value), false)
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
  await toggle.tap()
  await gone(p.locator('.turn-activity'))
  // CHECK path-mid-history-abort
  assert.deepEqual(await requests(), [['old', null, true]])
  assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  // CHECK path-mid-history-focus
  assert.ok(await focused(toggle))
  const anchored = await p.evaluate(() =>
    window.positions.map(([attached, a, b]) => attached && Math.abs(a - b) < 1),
  )
  assert.deepEqual(anchored, [true, true])
  await toggle.tap()
  await p.waitForFunction(() => window.pages.length === 2)
  await p.evaluate(() => {
    const reply = (text) => ({
      items: [{ id: 'same', type: 'commandExecution', status: 'completed', text }],
      nextCursor: null,
    })
    pages[1].done(reply('重读记录'))
    pages[0].done(reply('迟到记录'))
  })
  await p.getByText('重读记录', { exact: true }).waitFor()
  // CHECK path-mid-history-late
  assert.equal(await p.getByText('迟到记录', { exact: true }).count(), 0)
})

test('实时执行重连从首页重新读取，保留本轮实时项，丢弃旧分页及失效游标', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    const item = (id) => ({ id, type: 'commandExecution', status: 'completed', text: '记录' + id })
    window.pages = []
    await window.mount('TurnActivity.vue', {
      connected: true,
      inlineOutput: true,
      liveItems: [item('实时')],
      loadPage: (cursor, signal) =>
        new Promise((done) =>
          window.pages.push({
            cursor,
            signal,
            ok: (id, nextCursor = null) => done({ items: [item(id)], nextCursor }),
            fail: () => done(Promise.reject(new Error('合成读取失败'))),
          }),
        ),
    })
  })
  const commands = p.locator('.tool-item .tool-content pre')
  const older = button(p, '加载更早执行记录')
  assert.ok(await p.getByText('记录实时', { exact: true }).isVisible())
  // CHECK path-mid-live-loading
  assert.equal(await p.getByText('正在加载执行记录…').count(), 0)
  await p.evaluate(() => pages[0].fail())
  await p.getByRole('alert').waitFor()
  // CHECK path-mid-live-keep
  assert.deepEqual(await commands.allInnerTexts(), ['记录实时'])
  await button(p, '重试').click()
  await p.evaluate(() => pages[1].ok('旧首页', 'cursor1'))
  await older.click()
  await p.evaluate(() => pages[2].ok('旧第二页', 'cursor2'))
  await older.click()
  await patch(p, { connected: false })
  assert.ok(await p.evaluate(() => pages[3].signal.aborted))
  await patch(p, { connected: true })
  await p.evaluate(() => {
    pages[4].ok('新首页', 'cursor1')
    pages[3].ok('迟到')
  })
  await p.getByText('记录新首页').waitFor()
  // CHECK path-mid-live-reset
  assert.deepEqual(await commands.allInnerTexts(), ['记录新首页', '记录实时'])
  assert.deepEqual(await p.evaluate(() => pages.map((r) => r.cursor)), [
    null,
    null,
    'cursor1',
    'cursor2',
    null,
  ])
  await older.click()
  await p.evaluate(() => pages[5].ok('新第二页', 'cursor2'))
  assert.deepEqual(await commands.allInnerTexts(), ['记录新第二页', '记录新首页', '记录实时'])
  assert.equal(await p.getByRole('alert').count(), 0)
})

for (const automatic of [true, false]) {
  test(
    (automatic ? '自动' : '手动') + '补读五页文件差异，保留节选直至整段返回，手动每次最多四页',
    async (t) => {
      const p = await component(t)
      await p.evaluate(async (automatic) => {
        window.waiting = []
        await window.mount('TurnActivity.vue', {
          connected: true,
          inlineOutput: automatic,
          historical: !automatic,
          loadPage: async () => ({
            items: ['a', 'b'].map((id) => ({
              id,
              type: 'fileChange',
              text: id + '.txt',
              output: '+节选' + id,
              status: 'completed',
              truncatedOutput: true,
            })),
            nextCursor: null,
          }),
          loadContent: (id, field, offset) =>
            new Promise((done) => {
              const terminal = offset === 12 || id === 'b'
              waiting.push({
                args: [id, field, offset],
                release: () =>
                  done({ text: '+' + id + String(offset / 3), nextOffset: terminal ? null : offset + 3 }),
              })
            }),
        })
      }, automatic)
      const read = button(p, '查看完整输出')
      const rows = p.locator('.tool-item .diff-view')
      await rows.last().waitFor()
      const values = () => rows.evaluateAll((els) => els.map((el) => el.textContent.trim()))
      const requests = () => p.evaluate(() => waiting.map((r) => r.args))
      if (!automatic) {
        assert.deepEqual(await requests(), [])
        await read.first().click()
      }
      for (let i = 0; i < 4; i++) {
        await p.waitForFunction((i) => waiting.length > i, i)
        assert.equal((await requests()).length, i + 1)
        assert.deepEqual(await values(), ['+节选a', '+节选b'])
        await p.evaluate((i) => waiting[i].release(), i)
      }
      const first = '+a0+a1+a2+a3'
      if (automatic) {
        await p.waitForFunction(() => waiting.length === 5)
        assert.deepEqual(await values(), ['+节选a', '+节选b'])
        assert.equal(await button(p, '查看下一段输出').count(), 0)
      } else {
        const next = button(p, '查看下一段输出')
        await next.waitFor()
        // CHECK path-mid-diff-manual
        assert.deepEqual(await values(), [first, '+节选b'])
        assert.deepEqual(
          await requests(),
          [0, 3, 6, 9].map((off) => ['a', 'output', off]),
        )
        await next.click()
      }
      await p.evaluate(() => waiting[4].release())
      if (automatic) {
        await p.waitForFunction(() => waiting.length === 6)
        await p.evaluate(() => waiting[5].release())
        // CHECK path-mid-diff-auto
        assert.deepEqual(await values(), [first + '+a4', '+b0'])
        assert.deepEqual(await requests(), [
          ...[0, 3, 6, 9, 12].map((off) => ['a', 'output', off]),
          ['b', 'output', 0],
        ])
      } else {
        assert.deepEqual(await values(), ['+a4', '+节选b'])
        assert.deepEqual(
          await requests(),
          [0, 3, 6, 9, 12].map((off) => ['a', 'output', off]),
        )
        assert.ok(await p.getByText(/从偏移 12 开始/).isVisible())
      }
    },
  )
}

test('命令与输出复制复用单个 1500 毫秒反馈，重复点击替换定时器，卸载释放', async (t) => {
  const p = await component(t)
  await p.evaluate(() => {
    const real = window.setTimeout.bind(window)
    const clear = window.clearTimeout.bind(window)
    let seq = 800000
    const pending = new Map()
    window.cleared = []
    window.current = () => [...pending.keys()]
    window.fire = () => {
      for (const [id, fn] of pending) {
        pending.delete(id)
        fn()
      }
    }
    window.setTimeout = (fn, delay, ...rest) => {
      if (delay !== 1500) return real(fn, delay, ...rest)
      pending.set(++seq, fn)
      return seq
    }
    window.clearTimeout = (id) => {
      if (pending.delete(id)) window.cleared.push(id)
      else clear(id)
    }
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async () => {} },
    })
  })
  await mount(p, 'ChatItem.vue', {
    inlineActivity: true,
    item: { id: 'demo', type: 'commandExecution', text: '演示命令', output: '演示内容', status: 'completed' },
  })
  await button(p, '复制命令').click()
  await button(p, '已复制命令').click()
  await button(p, '复制输出').click()
  await button(p, '已复制输出').waitFor()
  // CHECK path-mid-copy-reset
  assert.deepEqual(await p.evaluate(() => [cleared, current()]), [[800001, 800002], [800003]])
  assert.ok(await button(p, '复制命令').isVisible())
  await p.evaluate(() => fire())
  await button(p, '复制输出').click()
  await button(p, '已复制输出').waitFor()
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK path-mid-copy-dispose
  assert.deepEqual(await p.evaluate(() => [cleared, current()]), [[800001, 800002, 800004], []])
})
