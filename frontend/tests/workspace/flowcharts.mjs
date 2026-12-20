import assert from 'node:assert/strict'
import { sendLiveFrame } from '../live-transcript.mjs'

const button = (view, name) => view.getByRole('button', { name, exact: true })
const graphic = (view) => view.locator('svg[role="img"][aria-label="Mermaid 流程图"]')
const source = [
  '%% 合成图',
  'flowchart LR',
  '  A["文档运行基础"] --> D["发布镜像"]',
  '  B["服务运行基础"] --> E["服务镜像"]',
  '  C["前端运行基础"] --> F["前端镜像"]',
  '  C --> G["测试镜像"]',
  '  H["编译产物"] --> D',
  '  I["应用构建结果"] --> E',
  '  I --> F',
  '  I --> G',
  '  J["程序与配置模板"] --> D',
  '  J --> E',
  '  J --> F',
  '  J --> G',
].join('\n')

async function fitsReader(page) {
  await page.waitForFunction(
    () => {
      const v = document.querySelector('.chart-scroll')
      const svg = v?.querySelector('svg')
      return (
        svg?.clientWidth > 0 &&
        svg.clientHeight > 0 &&
        v.scrollWidth <= v.clientWidth + 1 &&
        v.scrollHeight <= v.clientHeight + 1
      )
    },
    null,
    { timeout: 4000 },
  )
}

export async function assertStreamingChart({ page, sessionRow, updateAttention, controls, commandWrites }) {
  page.setDefaultTimeout(7000)
  updateAttention(false)
  await page.setViewportSize({ width: 375, height: 812 })
  await sessionRow('项目 A').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  for (let attempt = 0; controls.liveSelection?.scope?.target !== 'east' && attempt < 40; attempt++)
    await page.waitForTimeout(50)
  assert.equal(controls.liveSelection?.scope?.target, 'east')
  const stream = (update, status = 'inProgress') =>
    sendLiveFrame(controls, 'text' in update, [
      {
        id: 'turn',
        status,
        hasActivity: true,
        items: [{ id: 'chart-fixture', type: 'agentMessage', status, ...update }],
      },
    ])
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async (text) => {
          window.chartCopy = text
        },
      },
    })
  })
  const loaded = () =>
    page.evaluate(
      () => performance.getEntriesByType('resource').filter((r) => /flowchart/i.test(r.name)).length,
    )
  stream({ text: '## 流程图测试\n\n```mermaid\n' + source + '\n' })
  const message = page.locator('.message.agent').filter({ hasText: '流程图测试' })
  const code = message.locator('pre code')
  await code.waitFor()
  assert.equal(await loaded(), 0, 'no chart resources before a complete fence')
  assert.equal(await message.locator('.flowchart-slot').count(), 0)
  stream({ delta: '```' })
  const svg = graphic(message)
  await svg.waitFor()
  assert.ok((await loaded()) > 0)
  assert.equal(await code.isVisible(), false)
  assert.equal(await svg.locator('text').count(), 10)
  assert.match(await svg.textContent(), /程序与配置模板/)
  assert.ok((await svg.locator('path').count()) >= 12)
  const first = await svg.elementHandle()
  const light = await svg.evaluate((el) => getComputedStyle(el).fill)
  await page.evaluate(() => {
    document.documentElement.dataset.theme = 'dark'
  })
  assert.notEqual(await svg.evaluate((el) => getComputedStyle(el).fill), light)
  await button(message, '复制流程图源码').click()
  assert.equal(await page.evaluate(() => window.chartCopy), source + '\n')
  await button(message, '源码').click()
  await code.waitFor()
  assert.equal(await code.textContent(), source + '\n')
  stream({ delta: '\n\n后续文字' })
  await message.getByText('后续文字', { exact: true }).waitFor()
  assert.ok(await code.isVisible(), 'streaming preserves source mode')
  await button(message, '预览').click()
  stream({ delta: '\n\n回复完毕' }, 'completed')
  await message.getByText('回复完毕', { exact: true }).waitFor()
  assert.ok(await first.evaluate((el) => el.isConnected), 'the same chart survives stream completion')
  const opener = button(message, '放大查看流程图')
  assert.ok(await opener.evaluate((el) => el.clientHeight >= el.parentElement.clientHeight - 1))
  await opener.click()
  const dialog = page.getByRole('dialog', { name: '流程图', exact: true })
  await graphic(dialog).waitFor()
  for (const [width, height] of [
    [375, 812],
    [320, 570],
    [844, 390],
    [1280, 800],
  ]) {
    await page.setViewportSize({ width, height })
    await fitsReader(page)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    const close = await button(dialog, '关闭流程图').boundingBox()
    assert.ok(
      close &&
        close.x >= 0 &&
        close.x + close.width <= width &&
        close.y >= 0 &&
        close.y + close.height <= height,
    )
  }
  const size = await graphic(dialog).boundingBox()
  await button(dialog, '放大').click()
  assert.ok((await graphic(dialog).boundingBox()).width > size.width)
  await button(dialog, '缩小').click()
  await dialog.getByRole('button', { name: /恢复原始大小/ }).click()
  await button(dialog, '适应').click()
  await fitsReader(page)
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'detached' })
  assert.ok(await opener.evaluate((el) => el === document.activeElement))
  await button(message, '放大').click()
  await button(dialog, '关闭流程图').click()
  await dialog.waitFor({ state: 'detached' })
  assert.equal(commandWrites.length, 0)
}

export async function assertHistoryCharts({ page, sessionRow, updateAttention, commandWrites }) {
  page.setDefaultTimeout(7000)
  updateAttention(false)
  const external = []
  await page.context().route('https://example.invalid/**', async (route) => {
    external.push(route.request().url())
    await route.abort()
  })
  const history = [
    '~~~flowchart LR',
    'S[开始] --> Q{通过吗} -->|是| E[结束]',
    '~~~',
    '',
    '> ```mermaid',
    '> graph TD',
    '>   subgraph 模块',
    '>     A["<img src=x>"] --> B["中文节点"]',
    '>   end',
    '>   B --> C@{ img: "https://example.invalid/pic.png", label: "链接" }',
    '>   click A "https://example.invalid/link"',
    '>   class B dialog',
    '>   style B fill:#fcf',
    '> ```',
    '',
    '```mermaid',
    'flowchart TB',
    'A[broken -->',
    '```',
    '',
    '```mermaid',
    'flowchart TD',
    'A["' + 'x'.repeat(16000) + '"]',
    '```',
    '',
    '```mermaid',
    'sequenceDiagram',
    'A->>B: 你好',
    '```',
    '',
    '```text',
    'flowchart LR',
    'A --> B',
    '```',
  ].join('\n')
  await page.route('**/targets/east/threads/shared/transcript?*', (route) =>
    route.fulfill({
      json: {
        targetId: 'east',
        threadId: 'shared',
        epoch: 'east-epoch',
        nextCursor: null,
        turns: [
          {
            id: 'history',
            status: 'completed',
            items: [{ id: 'prior', type: 'agentMessage', text: history }],
          },
        ],
      },
    }),
  )
  await sessionRow('项目 A').click()
  const message = page.locator('.message.agent').filter({ hasText: 'sequenceDiagram' })
  const blocks = message.locator('.code-block')
  // Initial follow-to-tail and font layout can move the block away before
  // the lazy IntersectionObserver mounts. Keep it visible until it renders.
  await blocks.first().evaluate(async (block) => {
    await document.fonts.ready
    const until = performance.now() + 6000
    while (
      block.isConnected &&
      !block.querySelector('.flowchart-panel,.chart-error') &&
      performance.now() < until
    ) {
      block.scrollIntoView({ block: 'center' })
      await new Promise((resolve) => requestAnimationFrame(resolve))
    }
  })
  const graph = graphic(blocks.first())
  await graph.waitFor()
  assert.match(await graph.textContent(), /通过吗/)
  assert.ok(await graph.evaluate((el) => el.viewBox.baseVal.width > el.viewBox.baseVal.height))
  await blocks.nth(1).scrollIntoViewIfNeeded()
  const quoted = graphic(message.locator('blockquote'))
  await quoted.waitFor()
  assert.match(await quoted.textContent(), /中文节点/)
  assert.equal(
    await quoted.locator('a,image,script,foreignObject,style,[onclick],[href],[id],[style],[class]').count(),
    0,
  )
  assert.doesNotMatch(await quoted.evaluate((node) => node.outerHTML), /example\.invalid|url\(/i)
  await blocks.nth(2).scrollIntoViewIfNeeded()
  await blocks.nth(2).getByText('无法解析流程图，已保留源码').waitFor()
  await blocks.nth(3).scrollIntoViewIfNeeded()
  await blocks.nth(3).getByText('流程图过大，已保留源码').waitFor()
  for (const index of [2, 3, 4, 5]) {
    assert.ok(await blocks.nth(index).locator('pre code').isVisible())
    assert.ok(await button(blocks.nth(index), '复制代码').isVisible())
  }
  assert.equal(await graphic(message).count(), 2)
  assert.deepEqual(external, [])
  assert.equal(commandWrites.length, 0)
}

export async function assertChartCancellation({ page, sessionRow, updateAttention, commandWrites }) {
  page.setDefaultTimeout(7000)
  updateAttention(false)
  // Simulate a busy renderer, then an unavailable one. Do not hold up the
  // chat, leave a job running on another target, or lose the source.
  await page.evaluate(() => {
    const NativeWorker = window.Worker
    window.chartJobs = []
    window.Worker = class {
      constructor(url, options) {
        if (!String(url).includes('flowchartWorker')) return new NativeWorker(url, options)
        this.index = window.chartJobs.length
        if (this.index === 1) throw new Error('Synthetic worker unavailable')
      }
      postMessage() {
        window.chartJobs.push('running')
      }
      terminate() {
        window.chartJobs[this.index] = 'cancelled'
      }
    }
  })
  await page.route('**/targets/east/threads/shared/transcript?*', (route) =>
    route.fulfill({
      json: {
        targetId: 'east',
        threadId: 'shared',
        epoch: 'east-epoch',
        nextCursor: null,
        turns: [
          {
            id: 'fixture',
            status: 'completed',
            items: [{ id: 'diagram', type: 'agentMessage', text: '```mermaid\nflowchart LR\nA --> B\n```' }],
          },
        ],
      },
    }),
  )
  await sessionRow('项目 A').click()
  await page.waitForFunction(() => window.chartJobs?.[0] === 'running')
  await sessionRow('项目 B').locator('.thread-row').click()
  await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
  assert.deepEqual(await page.evaluate(() => window.chartJobs), ['cancelled'])
  assert.equal(await page.locator('.flowchart-slot').count(), 0)
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByText('流程图暂不可用，已保留源码').waitFor()
  await page.locator('.message.agent pre code').filter({ hasText: 'A --> B' }).waitFor()
  assert.equal(commandWrites.length, 0)
}
