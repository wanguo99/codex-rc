import { active, assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'
import { mountPlan } from './refresh-plan-mount.mjs'
const graph = (language, source) => '~~~' + language + '\n' + source + '\n~~~'
const userGraph = graph('mermaid', 'graph TD\nA[开始] --> B[完成]')

test('W13 流程图解析区分简写方向、注释头、无效头和未闭合边界', async (t) => {
  const p = await component(t)
  const headings = ['LR', 'RL', 'TB', 'BT', 'TD', 'unknown', '']
  const cases = [
    ...headings.map((name) => graph('flowchart ' + name, 'A-->B')),
    graph('MERMAID', '---\ntitle: 示例\n---\n%% 说明\ngraph LR\nA-->B'),
    graph('flowchart', 'flowchart BT\nA-->B'),
    graph('mermaid', '%% 仅注释'),
    graph('mermaid', 'stateDiagram\nA-->B'),
    graph('text', 'graph LR\nA-->B'),
    '~~~mermaid\ngraph BT\nA-->B\n',
  ]
  const slots = await p.evaluate(async (text) => {
    const { renderMarkdownBlocks } = await import('/src/markdown.ts')
    return renderMarkdownBlocks(text, true, []).map((block) => {
      const div = document.createElement('div')
      div.innerHTML = block.html
      const slot = div.querySelector('.flowchart-slot')
      return slot ? slot.dataset.flowchart || 'explicit' : null
    })
  }, cases.join('\n\n'))
  // CHECK rend-chart-syntax
  assert.deepEqual(slots, [
    ...['LR', 'RL', 'TB', 'BT', 'TD', 'TD', 'TD'].map((d) => 'flowchart ' + d),
    'explicit',
    'explicit',
    null,
    null,
    null,
    null,
  ])
})

test('W13 实际布局线程对节点数、边数与子图数有限制，失败后仍能渲染下一张图', async (t) => {
  const p = await component(t)
  const samples = [
    Array.from({ length: 141 }, (_, i) => 'A' + i + '[节点]').join('\n'),
    Array.from({ length: 241 }, () => 'A --> B').join('\n'),
    Array.from({ length: 41 }, (_, i) => 'subgraph S' + i + '\nA' + i + '\nend').join('\n'),
    'A --> B',
  ]
  const results = await p.evaluate(async (examples) => {
    const { renderFlowchart } = await import('/src/flowchart.ts')
    return await Promise.all(
      examples.map(async (body) => {
        const res = await renderFlowchart('flowchart LR\n' + body, new AbortController().signal)
        return typeof res === 'string' ? res : res?.svg.getAttribute('aria-label')
      }),
    )
  }, samples)
  // CHECK rend-chart-limit
  assert.deepEqual(results, ['limit', 'limit', 'limit', 'Mermaid 流程图'])
})

test('W13 近屏渲染限制每条前二十个占位，布局串行、超时、终止及空画布均可恢复', async (t) => {
  const p = await component(t)
  await p.evaluate(() => {
    const observer = class {
      constructor(fn, options) {
        this.fn = fn
        this.margin = options.rootMargin
      }
      observe(el) {
        this.node = el
        window.observers.push(this)
      }
      disconnect() {
        this.gone = true
      }
    }
    window.observers = []
    window.IntersectionObserver = observer
    window.workers = []
    window.Worker = class {
      postMessage(source) {
        this.source = source
        window.workers.push(this)
      }
      terminate() {
        this.terminated = true
      }
    }
    const nativeTimeout = window.setTimeout
    window.alarms = []
    window.setTimeout = (fn, delay, ...args) => {
      if (delay === 5000) {
        window.alarms.push(fn)
        return 0
      }
      return nativeTimeout(fn, delay, ...args)
    }
  })
  await mount(p, 'MessageContent.vue', { text: Array(21).fill(userGraph).join('\n\n') })
  await p.waitForFunction(() => observers.length === 20)
  // CHECK rend-chart-cap
  assert.equal(await p.locator('.flowchart-slot').count(), 21)
  assert.deepEqual(await p.evaluate(() => [...new Set(observers.map((x) => x.margin))]), ['360px'])
  assert.equal(await p.evaluate(() => workers.length), 0)
  await p.evaluate(() =>
    observers.forEach((o) => o.fn([{ isIntersecting: false }, { isIntersecting: true }])),
  )
  await tick(p)
  // CHECK rend-chart-queue
  assert.equal(await p.evaluate(() => workers.length), 1)
  assert.equal(await p.evaluate(() => workers[0].source), 'graph TD\nA[开始] --> B[完成]\n')
  await p.evaluate(() => alarms[0]())
  await p.waitForFunction(() => workers.length === 2)
  // CHECK rend-chart-timeout
  assert.ok(await p.evaluate(() => workers[0].terminated))
  await p.evaluate(() => workers[1].onerror())
  await p.waitForFunction(() => workers.length === 3)
  await p.evaluate(() => workers[2].onmessageerror())
  await p.waitForFunction(() => workers.length === 4)
  await p.evaluate(() => workers[3].onmessage({ data: { svg: '<svg></svg>', width: 10, height: 10 } }))
  await p.waitForFunction(() => workers.length === 5)
  // CHECK rend-chart-invalid
  assert.equal(await p.locator('.chart-error').count(), 4)
  await patch(p, { text: '正文' })
  await tick(p)
  // CHECK rend-chart-unmount
  assert.deepEqual(
    await p.evaluate(() => [
      workers.length,
      workers.every((w) => w.terminated),
      observers.every((o) => o.gone),
    ]),
    [5, true, true],
  )
})

test('W13 图表缩放受上下限约束，滚动、双向焦点循环、遮罩退出后恢复触发点', async (t) => {
  const p = await component(t, phone)
  const text = graph('flowchart LR', 'A[开始] --> B[测试] --> C[核对] --> D[转交] --> E[结束]')
  await mount(p, 'MessageContent.vue', { text })
  const trigger = button(p, '放大')
  await trigger.tap()
  const dlg = p.getByRole('dialog', { name: '流程图' })
  const zoomIn = button(dlg, '放大')
  const zoomOut = button(dlg, '缩小')
  const percent = dlg.locator('.zoom-reset')
  const region = dlg.getByRole('region', { name: '流程图，可双向滚动' })
  await dlg.waitFor()
  await tick(p)
  await zoomOut.focus()
  await p.keyboard.press('Shift+Tab')
  // CHECK rend-chart-backtab
  await active(region)
  await p.keyboard.press('Tab')
  // CHECK rend-chart-tab
  await active(zoomOut)
  await percent.click()
  for (let i = 0; i < 12 && (await zoomIn.isEnabled()); i++) await zoomIn.click()
  // CHECK rend-chart-maxzoom
  assert.equal(await percent.innerText(), '400%')
  assert.ok(await zoomIn.isDisabled())
  await region.focus()
  await region.evaluate((el) => {
    el.scrollLeft = 0
  })
  await region.press('ArrowRight')
  await p.waitForFunction(() => document.querySelector('.chart-scroll').scrollLeft > 0)
  // CHECK rend-chart-scroll
  assert.ok(await region.evaluate((el) => el.scrollWidth > el.clientWidth))
  for (let i = 0; i < 18 && (await zoomOut.isEnabled()); i++) await zoomOut.click()
  // CHECK rend-chart-minzoom
  assert.ok(await zoomOut.isDisabled())
  assert.ok(parseInt(await percent.innerText(), 10) <= 25)
  await p.locator('.chart-reader').tap({ position: { x: 2, y: 2 } })
  // CHECK rend-chart-dismiss
  await gone(dlg)
  await active(trigger)
  await button(p, '放大查看流程图').tap()
  await dlg.waitFor()
  await tick(p)
  // CHECK rend-chart-reopen
  assert.ok(await region.evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
  await button(dlg, '关闭流程图').click()
  await gone(dlg)
})

test('W13 计划与任务目标中可直接预览和复制图表，简写方向不改写剪贴板', async (t) => {
  const p = await component(t)
  const source = 'A[第一步] --> B[第二步]'
  const proposal = { revision: 'new', text: graph('flowchart LR', source) }
  const adoptedProposal = { ...proposal, revision: 'adopted' }
  const thread = { attached: true, status: 'idle', flags: [] }
  await p.evaluate(() => {
    window.copies = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (s) => copies.push(s) },
    })
  })
  const check = async (area) => {
    await button(area, '源码').click()
    assert.equal(await area.locator('pre code').textContent(), source + '\n')
    await button(area, '复制流程图源码').click()
    await button(area, '预览').click()
    await button(area, '放大').click()
    const reader = p.getByRole('dialog', { name: '流程图' })
    await button(reader, '关闭流程图').click()
    await button(area, '放大查看流程图').click()
    await reader.waitFor()
    await p.keyboard.press('Escape')
    await gone(reader)
  }
  await mountPlan(p, { data: { proposal, adoptedProposal }, busy: false, thread })
  // CHECK rend-chart-plan
  await check(p.locator('details').first())
  const adopted = p.locator('details').last()
  await adopted.locator('summary').click()
  // CHECK rend-chart-adopted
  await check(adopted)
  await mount(p, 'workspace/TaskGoal.vue', {
    thread,
    busy: false,
    stale: false,
    objective: '',
    startBlocked: '',
    writable: false,
    planMode: false,
    data: { hasGoals: true, goal: { objective: '测试目标', status: 'paused' }, adoptedProposal },
  })
  await adopted.locator('summary').click()
  // CHECK rend-chart-goal
  await check(adopted)
  assert.deepEqual(await p.evaluate(() => copies), Array(3).fill(source + '\n'))
})
