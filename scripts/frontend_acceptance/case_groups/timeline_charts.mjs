import { check } from './check.mjs'

const button = (loc, name) => loc.getByRole('button', { name, exact: true })
const frames = (p) =>
  p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
export async function syntax(p, slots, cases, graph, mount, patch) {
  const delayed = 'W13-123',
    explicit = 'W13-124',
    legacy = 'W13-125',
    quote = 'W13-126'
  const ids = ['W13-127', 'W13-128', 'W13-129', 'W13-130', 'W13-131', 'W13-132', 'W13-132']
  for (const [i, direction] of ['LR', 'RL', 'TB', 'BT', 'TD', 'TD', 'TD'].entries()) {
    check(ids[i], [slots[i], cases[i].split('\n')[1]], ['flowchart ' + direction, 'A-->B'])
  }
  check(legacy, [slots[7], cases[7].includes('graph LR')], ['explicit', true])
  check(explicit, [slots[8], cases[8].includes('flowchart BT')], ['explicit', true])
  const raw = ['W13-134', 'W13-133', 'W13-135']
  await mount(p, 'MessageContent.vue', { text: cases.slice(9).join('\n\n'), streaming: true })
  const blocks = p.locator('.code-block')
  for (const [i, id] of raw.entries()) {
    const item = blocks.nth(i)
    check(
      id,
      [
        slots[i + 9],
        await item.locator('.flowchart-slot').count(),
        await button(item, '复制代码').isVisible(),
        await item.locator('code').textContent(),
      ],
      [null, 0, true, cases[i + 9].split('\n').slice(1, -1).join('\n') + '\n'],
    )
  }
  check(
    delayed,
    [
      slots.at(-1),
      await p.locator('.flowchart-slot').count(),
      await p.evaluate(
        () =>
          performance
            .getEntriesByType('resource')
            .filter((e) => /FlowchartPreview|flowchartWorker/.test(e.name)).length,
      ),
    ],
    [null, 0, 0],
  )
  const graphText = graph('flowchart LR', 'A[分支] --> B[确定]')
  await patch(p, { text: graphText, streaming: false })
  const thumbnail = button(p, '放大查看流程图')
  await thumbnail.waitFor()
  const source = 'W13-150',
    preview = 'W13-151',
    copy = 'W13-152',
    reuse = 'W13-137'
  await p.evaluate(() => {
    window.lastGraph = document.querySelector('.chart-thumbnail svg')
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (text) => (window.copied = text) },
    })
  })
  await button(p, '源码').click()
  const original = 'A[分支] --> B[确定]\n'
  check(
    source,
    [
      await thumbnail.isVisible(),
      await blocks.locator('pre').isVisible(),
      await blocks.locator('code').textContent(),
    ],
    [false, true, original],
  )
  await button(p, '复制流程图源码').click()
  check(copy, await p.evaluate(() => window.copied), original)
  await patch(p, { text: graphText + '\n\n后续正文' })
  await p.getByText('后续正文', { exact: true }).waitFor()
  const same = () => p.evaluate(() => document.querySelector('.chart-thumbnail svg') === window.lastGraph)
  check(
    reuse,
    [await same(), await thumbnail.isVisible(), await button(p, '预览').isVisible()],
    [true, false, true],
  )
  await button(p, '预览').click()
  check(
    preview,
    [await same(), await thumbnail.isVisible(), await blocks.locator('pre').isVisible()],
    [true, true, false],
  )
  const text = graph('mermaid', '---\ntitle: 图\n---\n%% 仅注释\nflowchart LR\nA[引用节点] --> B[完成]')
    .split('\n')
    .map((line) => '> ' + line)
    .join('\n')
  await patch(p, { text })
  const image = p.locator('blockquote .chart-thumbnail svg')
  await image.waitFor()
  check(
    quote,
    [(await image.textContent()).includes('引用节点'), await image.getAttribute('aria-label')],
    [true, 'Mermaid 流程图'],
  )
  check(explicit, await p.locator('blockquote .flowchart-slot').count(), 1)
}
export async function errors(p, results, graph, mount) {
  const budget = 'W13-140',
    large = 'W13-142',
    invalid = 'W13-143'
  check(budget, results, ['limit', 'limit', 'limit', 'Mermaid 流程图'])
  const bodies = ['flowchart TD\nA[' + 'x'.repeat(16000) + ']', 'flowchart TB\nA[broken -->']
  await mount(p, 'MessageContent.vue', { text: bodies.map((body) => graph('mermaid', body)).join('\n\n') })
  const blocks = p.locator('.code-block')
  for (const [i, id] of [large, invalid].entries()) {
    const block = blocks.nth(i)
    await block.scrollIntoViewIfNeeded()
    const error = block.locator('.chart-error')
    await error.waitFor()
    check(
      id,
      [
        await error.innerText(),
        (await block.locator('code').textContent()) === bodies[i] + '\n',
        await button(block, '复制代码').isVisible(),
        await block.locator('.flowchart-panel').count(),
      ],
      [i ? '无法解析流程图，已保留源码' : '流程图过大，已保留源码', true, true, 0],
    )
  }
}
export async function deferred(p) {
  const cap = 'W13-136',
    load = 'W13-138'
  check(
    cap,
    [
      await p.evaluate(() => window.observers.length),
      await p.locator('.code-block').count(),
      await p.locator('.code-block').last().getByRole('button', { name: '复制代码' }).isVisible(),
    ],
    [20, 21, true],
  )
  const observed = await p.evaluate(() => {
    const first = window.observers[0]
    first.fn([{ isIntersecting: true }, { isIntersecting: false }])
    return [first.margin, first.node.classList.contains('code-block'), !!first.gone]
  })
  check(load, [observed, await p.evaluate(() => window.workers.length)], [['360px', true, false], 0])
}
export async function queue(p) {
  const id = 'W13-139'
  check(
    id,
    await p.evaluate(() => [
      window.workers.length,
      window.observers.filter((o) => o.gone).length,
      window.workers[0].source,
    ]),
    [1, 20, 'graph TD\nA[开始] --> B[完成]\n'],
  )
}
export async function stopped(p, index) {
  const id = index === 1 ? 'W13-146' : 'W13-147'
  const retired = await p.evaluate((i) => {
    const w = window.workers[i]
    return [
      w.terminated,
      w.onmessage,
      w.onmessageerror,
      w.onerror,
      window.workers.length,
      window.workers.at(-1).source === w.source,
    ]
  }, index)
  check(id, retired, [true, null, null, null, index + 2, true])
}
export async function failed(p) {
  const id = 'W13-144'
  check(
    id,
    [
      await p.locator('.chart-error').allTextContents(),
      await p.locator('.code-block').first().locator('code').isVisible(),
      await button(p.locator('.code-block').first(), '复制代码').isVisible(),
    ],
    [Array(4).fill('流程图暂不可用，已保留源码'), true, true],
  )
}
export async function limits(p) {
  const size = 'W13-140',
    clean = 'W13-141'
  const result = await p.evaluate(async () => {
    const { renderFlowchart } = await import('/src/flowchart.ts')
    const original = window.Worker
    const checked = []
    let payload
    window.Worker = class {
      postMessage() {
        queueMicrotask(() => this.onmessage({ data: payload }))
      }
      terminate() {}
    }
    try {
      const picture =
        '<svg><g><a href="#link">图</a><image/><text fill="navy" stroke="currentColor">合成节点</text></g></svg>'
      for (const [width, height, svg] of [
        [0, 1, picture],
        [1, 12001, picture],
        [12001, 1, picture],
        [1, 1, 'x'.repeat(320001)],
        [12000, 12000, picture],
      ]) {
        payload = { width, height, svg }
        const r = await renderFlowchart('graph TD\nA-->B', new AbortController().signal)
        checked.push(
          r && [
            r.svg.getAttribute('role'),
            r.svg.getAttribute('aria-label'),
            r.svg.querySelectorAll('a,image,[href],[fill]').length,
            r.svg.querySelector('text')?.getAttribute('stroke'),
          ],
        )
      }
      return checked
    } finally {
      window.Worker = original
    }
  })
  check(size, result.slice(0, 4), Array(4).fill(null))
  check(clean, result[4], ['img', 'Mermaid 流程图', 0, 'currentColor'])
}
export async function fit(p, region, percent) {
  const id = 'W13-170',
    rotate = 'W13-171'
  const measure = () =>
    region.evaluate((el) => {
      const svg = el.querySelector('svg'),
        box = svg.viewBox.baseVal
      const scale = Math.min(2, el.clientWidth / box.width, el.clientHeight / box.height)
      return [
        el.scrollWidth <= el.clientWidth + 1,
        el.scrollHeight <= el.clientHeight + 1,
        Math.round(100 * scale),
      ]
    })
  const portrait = await measure()
  check(id, portrait, [true, true, parseInt(await percent.innerText(), 10)])
  await p.setViewportSize({ width: 820, height: 390 })
  await frames(p)
  const landscape = await measure()
  check(
    rotate,
    [landscape, portrait[2] !== landscape[2]],
    [[true, true, parseInt(await percent.innerText(), 10)], true],
  )
  await p.setViewportSize({ width: 390, height: 820 })
  await frames(p)
  check(rotate, await measure(), portrait)
}
export async function keyboard(region) {
  const id = 'W13-178'
  check(
    id,
    await region.evaluate((el) => [
      el === document.activeElement,
      el.scrollLeft > 0,
      el.scrollWidth > el.clientWidth,
      el.getAttribute('aria-label'),
    ]),
    [true, true, true, '流程图，可双向滚动'],
  )
}
export async function escape(p, dlg, trigger) {
  const id = 'W13-182'
  await trigger.tap()
  await dlg.waitFor()
  await p.evaluate(() => {
    window.outerEsc = 0
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') window.outerEsc++
    })
  })
  await p.keyboard.press('Escape')
  await dlg.waitFor({ state: 'hidden' })
  check(
    id,
    [await p.evaluate(() => window.outerEsc), await trigger.evaluate((el) => document.activeElement === el)],
    [0, true],
  )
}
