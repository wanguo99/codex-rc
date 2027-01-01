import { active, assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'

const body = 'A --> B\n'
const text = '~~~flowchart LR\n' + body + '~~~'

test('W13 流程图布局中或解析失败时均可通过普通代码按钮复制围栏原文', async (t) => {
  const p = await component(t)
  await p.evaluate(() => {
    window.clip = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (value) => clip.push(value) },
    })
    window.Worker = class {
      postMessage(value) {
        window.job = this
        this.input = value
      }
      terminate() {
        this.done = true
      }
    }
  })
  await mount(p, 'MessageContent.vue', { text })
  await p.waitForFunction(() => !!window.job)
  const copy = p.locator('.code-header [data-copy-code]')
  await button(p, '复制代码').click()
  // CHECK mid-chart-wait
  assert.deepEqual(await p.evaluate(() => [job.input, ...clip]), ['flowchart LR\n' + body, body])
  await p.evaluate(() => job.onmessage({ data: { error: 'syntax' } }))
  await p.getByText('无法解析流程图，已保留源码').waitFor()
  await copy.click()
  // CHECK mid-chart-failed
  assert.deepEqual(await p.evaluate(() => [job.done, ...clip]), [true, body, body])
  assert.equal(await p.locator('.flowchart-panel').count(), 0)
  assert.equal(await p.locator('.code-block code').textContent(), body)
})

test('W13 布局模块发回图形与宽高，查看大图期间保留源码视图且不重复布局', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(() => {
    const RealWorker = window.Worker
    window.layouts = []
    window.Worker = class extends RealWorker {
      constructor(...args) {
        super(...args)
        this.addEventListener('message', ({ data }) =>
          layouts.push({
            keys: Object.keys(data).sort(),
            isSvg: data.svg?.includes('<svg'),
            width: data.width,
            height: data.height,
          }),
        )
      }
    }
  })
  await mount(p, 'MessageContent.vue', { text })
  const canvas = p.locator('.chart-thumbnail .chart-canvas')
  await canvas.locator('svg').waitFor()
  const [layout] = await p.evaluate(() => layouts)
  // CHECK mid-chart-layout
  assert.deepEqual(layout.keys, ['height', 'svg', 'width'])
  assert.ok(layout.isSvg && layout.height > 0 && layout.width > 0)
  assert.equal(await canvas.evaluate((el) => parseFloat(el.style.maxWidth)), layout.width)
  await button(p, '源码').tap()
  const enlarge = button(p, '放大')
  await enlarge.tap()
  const dlg = p.getByRole('dialog', { name: '流程图' })
  await dlg.locator('.chart-canvas svg').waitFor()
  await button(dlg, '关闭流程图').tap()
  await gone(dlg)
  await active(enlarge)
  // CHECK mid-chart-source
  assert.ok(await p.locator('.code-block pre').isVisible())
  assert.ok(await canvas.isHidden())
  assert.equal(await p.evaluate(() => layouts.length), 1)
  assert.ok(await button(p, '预览').isVisible())
})

test('W13 已展开的回复时间在完成时原位增加结束时间，焦点和展开状态不变', async (t) => {
  const p = await component(t)
  const item = {
    id: 'reply',
    type: 'agentMessage',
    text: '合成正文',
    status: 'inProgress',
    startedAtMs: 1700000000000,
  }
  await mount(p, 'ChatItem.vue', { item })
  const stamp = p.locator('.message-timestamp')
  const full = p.locator('.timestamp-full')
  await stamp.click()
  assert.doesNotMatch(await full.textContent(), /完成/)
  await patch(p, { item: { ...item, status: 'completed', completedAtMs: item.startedAtMs + 12000 } })
  // CHECK mid-chart-clock
  assert.match(await full.textContent(), /开始：.+ · 完成：/)
  await active(stamp)
  assert.equal(await stamp.getAttribute('aria-expanded'), 'true')
  assert.equal(await stamp.getAttribute('aria-label'), await full.textContent())
})

for (const [mode, kind] of [
  ['inline', '实时记录'],
  ['historical', '历史记录'],
  ['summary', '详情摘要'],
]) {
  test('W14 ' + kind + '续页错误也能用加载更早恢复，断线保留旧页和双入口', async (t) => {
    const p = await component(t, mode === 'historical' ? phone : {})
    await p.evaluate(async (mode) => {
      window.reads = []
      const loadPage = async (cursor) => {
        reads.push(cursor)
        if (reads.length === 2 || reads.length === 5) throw Error('模拟续页失败')
        return {
          items: [
            {
              id: cursor ? 'old' : 'today',
              type: 'commandExecution',
              text: cursor ? '早期执行项' : '当前执行项',
            },
          ],
          nextCursor: cursor ? null : 'more',
        }
      }
      if (mode === 'summary') {
        await window.mount('ThreadDetails.vue', {
          connected: true,
          thread: { id: 'sample', flags: [] },
          turns: [{ id: 'turn', hasActivity: true }],
          loadDetails: async () => ({ children: [], goal: null }),
          activityPage: (_turn, cursor) => loadPage(cursor),
        })
      } else {
        await window.mount('TurnActivity.vue', {
          connected: true,
          inlineOutput: mode === 'inline',
          historical: mode === 'historical',
          loadPage,
        })
      }
    }, mode)
    if (mode === 'summary') await button(p, '执行摘要').click()
    const earlier = button(p, '加载更早执行记录')
    const retry = button(p, '重试')
    const rows = p.locator('.tool-item')
    await earlier.click()
    await retry.waitFor()
    assert.ok((await earlier.isEnabled()) && (await retry.isEnabled()))
    assert.equal(await rows.count(), 1)
    await earlier.click()
    await gone(earlier)
    // CHECK mid-act-recover
    assert.deepEqual(await p.evaluate(() => reads), [null, 'more', 'more'])
    assert.equal(await rows.count(), 2)
    assert.match(await rows.first().textContent(), /早期执行项/)
    assert.equal(await retry.count(), 0)
    await patch(p, { connected: false })
    await patch(p, { connected: true })
    await earlier.click()
    await retry.waitFor()
    await patch(p, { connected: false })
    // CHECK mid-act-frozen
    assert.ok((await earlier.isDisabled()) && (await retry.isDisabled()))
    assert.equal(await rows.count(), 1)
    assert.match(await rows.first().textContent(), /当前执行项/)
    assert.equal(await p.getByText('后台未连接，暂时无法加载。').count(), 0)
    assert.deepEqual(await p.evaluate(() => reads), [null, 'more', 'more', null, 'more'])
  })
}

const item = {
  id: 'one',
  type: 'commandExecution',
  text: '合成命令',
  output: '节选',
  truncatedOutput: true,
  status: 'completed',
}
test('W14 重连后旧输出晚归，不解除新的补读占用，仍按顺序处理实时新增的第二项', async (t) => {
  const p = await component(t)
  await p.evaluate(async (live) => {
    window.parts = []
    await window.mount('TurnActivity.vue', {
      connected: true,
      inlineOutput: true,
      liveItems: [live],
      loadPage: async () => ({ items: [], nextCursor: null }),
      loadContent: (id, _field, offset, signal) =>
        new Promise((resolve) => {
          parts.push({ id, offset, signal, finish: (text) => resolve({ text, nextOffset: null }) })
        }),
    })
  }, item)
  await patch(p, { connected: false })
  await patch(p, { connected: true })
  await p.waitForFunction(() => parts.length === 2)
  await p.evaluate(() => parts[0].finish('过时内容'))
  await patch(p, { liveItems: [{ ...item, id: 'two' }] })
  await tick(p)
  // CHECK mid-act-lock
  assert.deepEqual(await p.evaluate(() => parts.map((x) => [x.id, x.signal.aborted])), [
    ['one', true],
    ['one', false],
  ])
  await p.evaluate(() => parts[1].finish('首项完整结果'))
  await p.waitForFunction(() => parts.length === 3)
  assert.deepEqual(await p.evaluate(() => parts.map((x) => x.id)), ['one', 'one', 'two'])
  await p.evaluate(() => parts[2].finish('次项完整结果'))
  await p.getByText('次项完整结果', { exact: true }).waitFor()
  assert.equal(await p.getByText('过时内容').count(), 0)
})

test('W14 打开的输出详情与行内视图一起接收本轮增量及完整补读，保留关闭焦点', async (t) => {
  const p = await component(t)
  await p.evaluate(async (item) => {
    window.reads = []
    await window.mount('TurnActivity.vue', {
      connected: true,
      inlineOutput: true,
      liveItems: [{ ...item, status: 'inProgress' }],
      loadPage: async () => ({ items: [], nextCursor: null }),
      loadContent: (...args) =>
        new Promise((resolve) => {
          reads.push(args[0])
          window.finish = () => resolve({ text: '完整结果', nextOffset: null })
        }),
    })
  }, item)
  await button(p, '查看输出详情').click()
  const dialog = p.getByRole('dialog', { name: '输出详情' })
  const both = p.locator('.tool-content pre').filter({ hasText: '结果' })
  assert.equal(await dialog.locator('pre').textContent(), '节选')
  await patch(p, { liveItems: [{ ...item, output: '新增结果', status: 'inProgress' }] })
  // CHECK mid-act-dialog-live
  assert.deepEqual(await both.allTextContents(), ['新增结果', '新增结果'])
  assert.deepEqual(await p.evaluate(() => reads), [])
  await patch(p, { liveItems: [item] })
  await p.waitForFunction(() => !!window.finish)
  await p.evaluate(() => finish())
  await dialog.getByText('完整结果').waitFor()
  // CHECK mid-act-dialog-full
  assert.deepEqual(await both.allTextContents(), ['完整结果', '完整结果'])
  assert.deepEqual(await p.evaluate(() => reads), ['one'])
  await active(button(dialog, '关闭详情'))
})
