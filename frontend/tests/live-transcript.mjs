import assert from 'node:assert/strict'

export function sendLiveFrame(
  controls,
  reset,
  turns,
  activity,
  subscription = controls.liveSelection.subscription,
) {
  const { scope } = controls.liveSelection
  controls.eventSocket.send(
    JSON.stringify({
      type: 'transcript.live',
      schemaVersion: 2,
      subscription,
      targetId: scope.target,
      epoch: scope.epoch,
      threadId: scope.threadId,
      reset,
      turns,
      activity,
    }),
  )
}

export async function assertLiveTranscript(page, controls, reads) {
  assert.equal(await page.locator('.turn-completion').count(), 0)
  await page.waitForFunction(() => !!document.querySelector('.transcript .message'))
  // The fixture HTTP history intentionally contains no streamed item. Only
  // the selected authenticated WSS subscription can make it visible.
  await controls.waitForLiveSelection('east', 'shared')
  const streamReply = (...args) => sendLiveFrame(controls, ...args)
  const liveTurn = { id: 'turn', status: 'inProgress', hasActivity: true, items: [] }
  streamReply(true, [
    {
      ...liveTurn,
      items: [
        { id: 'reply', type: 'agentMessage', status: 'completed', text: '项目 A 最近消息' },
        { id: 'streamed-reply', type: 'agentMessage', status: 'inProgress', text: '实时输出第一行' },
      ],
    },
  ])
  const streamed = page.locator('.transcript .message.agent').filter({ hasText: '实时输出第一行' })
  await streamed.waitFor()
  assert.equal(await streamed.count(), 1)
  streamReply(false, [
    {
      ...liveTurn,
      items: [
        { id: 'streamed-reply', type: 'agentMessage', status: 'inProgress', delta: '\n实时输出第二行' },
      ],
    },
  ])
  await streamed.getByText('实时输出第二行', { exact: false }).waitFor()
  assert.equal(await streamed.count(), 1)
  assert.match(await streamed.innerText(), /实时输出第一行[\s\S]*实时输出第二行/)
  // A late patch from another selection must not be rendered.
  controls.eventSocket.send(
    JSON.stringify({
      type: 'transcript.live',
      schemaVersion: 2,
      subscription: controls.liveSelection.subscription - 1,
      targetId: 'east',
      epoch: controls.liveSelection.scope.epoch,
      threadId: controls.liveSelection.scope.threadId,
      reset: false,
      turns: [{ ...liveTurn, items: [{ id: 'streamed-reply', type: 'agentMessage', delta: '不应该显示' }] }],
    }),
  )
  await page.waitForTimeout(100)
  assert.equal(await page.getByText('不应该显示', { exact: false }).count(), 0)

  const execution = page.getByRole('switch', { name: '实时执行记录', exact: true })
  assert.equal(await execution.getAttribute('aria-checked'), 'false')
  const historical = page.getByRole('button', { name: '执行记录', exact: true })
  assert.equal(await historical.count(), 0)
  const activityReads = () => reads.filter((path) => path.endsWith('/activity')).length
  const outputReads = () => reads.filter((path) => path.endsWith('/items/command')).length
  assert.equal(activityReads(), 0)
  assert.equal(outputReads(), 0)
  const priorSubscription = controls.liveSelection.subscription
  await execution.focus()
  await execution.press('Space')
  for (let attempt = 0; !controls.liveSelection.activity && attempt < 40; attempt++)
    await page.waitForTimeout(50)
  const enabledSubscription = controls.liveSelection.subscription
  assert.ok(controls.liveSelection.activity && enabledSubscription > priorSubscription)
  assert.equal(await execution.getAttribute('aria-checked'), 'true')
  await page.locator('.tool-content pre').getByText('完整合成输出', { exact: true }).waitFor()
  assert.equal(outputReads(), 2)
  assert.equal(await page.getByRole('button', { name: '加载更多输出', exact: true }).count(), 0)
  assert.equal(await page.locator('details.tool-item').count(), 0)
  const command = {
    id: 'running',
    type: 'commandExecution',
    text: '合成运行命令',
    status: 'inProgress',
    activityActions: [
      { type: 'read', text: 'fixture.txt' },
      { type: 'search', text: 'fixture query' },
    ],
  }
  const fileChange = {
    id: 'diff',
    type: 'fileChange',
    text: 'fixture.txt',
    status: 'completed',
    output: '@@ -1 +1 @@\n-old fixture\n+new fixture',
  }
  const activity = (output) => ({ turnId: 'turn', items: [{ ...command, output }, fileChange] })
  streamReply(
    true,
    [
      {
        ...liveTurn,
        items: [
          {
            id: 'streamed-reply',
            type: 'agentMessage',
            status: 'inProgress',
            text: '实时输出第一行\n实时输出第二行',
          },
        ],
      },
    ],
    activity('命令实时输出第一行'),
  )
  await page.getByText('命令实时输出第一行', { exact: true }).waitFor()
  await page.getByText('读取 fixture.txt', { exact: true }).waitFor()
  await page.getByText('搜索 fixture query', { exact: true }).waitFor()
  await page.locator('.tool-change-add').getByText('+1', { exact: true }).waitFor()
  await page.locator('.diff-add').getByText('+new fixture', { exact: true }).waitFor()
  streamReply(false, [], activity('命令实时输出第一行\n命令实时输出第二行'))
  const output = page.locator('.tool-content pre').filter({ hasText: '命令实时输出第二行' })
  await output.waitFor()
  assert.equal(await output.count(), 1)
  assert.equal(activityReads(), 1)
  assert.equal(outputReads(), 2)
  const panel = page.getByRole('region', { name: '执行输出', exact: true })
  const longOutput = Array.from({ length: 40 }, (_, index) => '合成输出 ' + index).join('\n')
  streamReply(false, [], activity(longOutput))
  await panel.getByText(/合成输出 39/).waitFor()
  const geometry = await panel.evaluate((view) => ({
    height: view.clientHeight,
    content: view.scrollHeight,
    remaining: view.scrollHeight - view.clientHeight - view.scrollTop,
  }))
  assert.ok(geometry.height <= 320 && geometry.content > geometry.height && geometry.remaining <= 2)
  await panel.focus()
  await panel.press('Home')
  await page.waitForFunction(() => document.querySelector('.activity-scroll')?.scrollTop === 0)
  streamReply(false, [], activity(longOutput + '\n查看旧输出时的新行'))
  await panel.getByText(/查看旧输出时的新行/).waitFor({ state: 'attached' })
  assert.equal(await panel.evaluate((view) => view.scrollTop), 0)
  const completedAt = await page.evaluate(() => new Date(2025, 11, 7, 22, 1).getTime() / 1000)
  streamReply(false, [
    {
      ...liveTurn,
      status: 'completed',
      startedAt: completedAt - 53,
      completedAt,
      durationMs: 53000,
      items: [{ id: 'streamed-reply', type: 'agentMessage', status: 'completed', delta: '\n实时输出完成' }],
    },
  ])
  await streamed.getByText('实时输出完成', { exact: false }).waitFor()
  const worked = page.locator('.turn-completion').filter({ hasText: 'Worked for 53s' })
  await worked.waitFor()
  assert.equal(await worked.locator('time').innerText(), '22:01')
  assert.equal(
    await worked.locator('time').getAttribute('datetime'),
    new Date(completedAt * 1000).toISOString(),
  )
  assert.equal(await page.locator('.execution-switch + .turn-completion').count(), 1)
  assert.equal(await execution.getAttribute('aria-checked'), 'true')
  // EX16. A completed live turn becomes an on-demand record on the next turn.
  const next = {
    ...liveTurn,
    id: 'next-turn',
    items: [{ id: 'next-reply', type: 'agentMessage', status: 'inProgress', text: '下一轮实时正文' }],
  }
  const newPage = page.waitForResponse((response) => response.url().includes('/turns/next-turn/activity'))
  streamReply(false, [next], { ...activity('下一轮执行输出'), turnId: next.id })
  await panel.getByText('下一轮执行输出', { exact: true }).waitFor({ timeout: 5000 })
  await historical.waitFor({ timeout: 5000 })
  assert.equal(await historical.getAttribute('aria-expanded'), 'false')
  assert.equal(await execution.getAttribute('aria-checked'), 'true')
  assert.equal(controls.liveSelection.subscription, enabledSubscription)
  await newPage
  assert.deepEqual(
    reads.filter((path) => path.endsWith('/activity')).map((path) => path.split('/').at(-2)),
    ['turn', 'next-turn'],
  )
  assert.equal(outputReads(), 2)
  await execution.click()
  await panel.waitFor({ state: 'detached' })
  for (let attempt = 0; controls.liveSelection.activity && attempt < 40; attempt++)
    await page.waitForTimeout(50)
  assert.ok(!controls.liveSelection.activity && controls.liveSelection.subscription > enabledSubscription)
  streamReply(false, [], activity('关闭后不应该显示'), enabledSubscription)
  assert.equal(await execution.getAttribute('aria-checked'), 'false')
  assert.equal(await page.getByText('关闭后不应该显示', { exact: true }).count(), 0)
  assert.equal(activityReads(), 2)
  streamReply(true, [])
  // Wait for a subsequent frame so retention cannot pass before the empty reset is processed.
  streamReply(false, [
    {
      ...next,
      items: [
        { id: 'next-reply', type: 'agentMessage', status: 'inProgress', text: '下一轮实时正文，重连后继续' },
      ],
    },
  ])
  await page.locator('.transcript .message.agent').filter({ hasText: '下一轮实时正文，重连后继续' }).waitFor()
  assert.equal(await streamed.count(), 1)
  assert.match(await streamed.innerText(), /实时输出第一行[\s\S]*实时输出第二行[\s\S]*实时输出完成/)
}

export async function assertLiveMarkdown(page, controls) {
  await controls.waitForLiveSelection('east', 'shared')

  await page.evaluate(() => {
    window.fixtureCopiedText = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (text) => window.fixtureCopiedText.push(text) },
    })
  })
  const path = 'fixture/' + 'x'.repeat(180) + '/report.txt'
  const commandText = "printf '%s' fixture"
  const first = [
    '# 流式标题',
    '',
    '$x^2$ 和 $$x+y$$ 以及 $\\href{https://unsafe.invalid}{x}$ 和 $x^{$',
    '',
    '- **流式列表**',
    '',
    '[测试链接](javascript:void(0)) [本地](file:///fixture) ![图片](https://image.invalid/x)',
    '',
    'https://bare.invalid/path www.bare.invalid test@example.invalid',
    '',
    '[文档](https://docs.invalid/page?a=1&b=2) <http://example.invalid/guide> `https://code.invalid/`',
    '',
    '| 文件 | 计算值 |',
    '| --- | --- |',
    `| ${path} | =1+1 |`,
    '',
    '```bash',
    commandText,
  ].join('\n')
  const remainder = [
    '\n```',
    '```json\n{"fixture":true}\n```',
    '```javascript\nconst message = "hello"\n```',
    '```typescript\ninterface Task { title: string }\n```',
    '    indented fixture\n',
  ].join('\n\n')
  const turn = (update, status = 'inProgress') => ({
    id: 'turn',
    status,
    hasActivity: true,
    items: [{ id: 'markdown-fixture', type: 'agentMessage', status, ...update }],
  })
  sendLiveFrame(controls, true, [turn({ text: first })])
  const message = page.locator('.message.agent').filter({ hasText: '流式标题' })
  await message.getByRole('heading', { name: '流式标题', exact: true }).waitFor()
  await message.locator('li strong').getByText('流式列表', { exact: true }).waitFor()
  async function verifyLinks() {
    const links = message.getByRole('link')
    assert.deepEqual(
      await links.evaluateAll((nodes) => nodes.map((a) => [a.textContent, a.href, a.target, a.rel])),
      [
        ['文档', 'https://docs.invalid/page?a=1&b=2', '_blank', 'noopener noreferrer'],
        ['http://example.invalid/guide', 'http://example.invalid/guide', '_blank', 'noopener noreferrer'],
      ],
    )
    assert.equal(await message.locator('img').count(), 0)
    assert.ok(
      (await message.innerText()).includes('https://bare.invalid/path www.bare.invalid test@example.invalid'),
    )
  }
  await verifyLinks()
  const table = message.getByRole('table')
  await table.getByText(path, { exact: true }).waitFor()
  const commandCopy = message.getByRole('button', { name: '复制命令', exact: true })
  await commandCopy.waitFor()
  const tableCopy = message.getByRole('button', { name: '复制表格', exact: true })
  await tableCopy.focus()
  sendLiveFrame(controls, false, [turn({ delta: remainder })])
  await message.getByText('indented fixture', { exact: false }).waitFor()
  assert.ok(await tableCopy.evaluate((button) => button === document.activeElement))
  assert.equal(await message.locator('code.language-json .hljs-attr').count(), 0)

  for (const width of [1280, 390, 320]) {
    await page.setViewportSize({ width, height: 800 })
    await page.locator(width <= 760 ? '.workspace.mobile-layout' : '.workspace:not(.mobile-layout)').waitFor()
    await table.evaluate(async (element) => {
      await document.fonts.ready
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      if (!element.isConnected) throw new Error('Table replaced during resize')
    })
    assert.ok(
      await table.evaluate((element) => {
        const scroll = element.closest('.table-scroll')
        const text = element.tBodies[0].rows[0].cells[0].querySelector('.table-cell-text')
        return (
          scroll.scrollWidth <= scroll.clientWidth + 1 &&
          text.scrollWidth <= text.clientWidth + 1 &&
          text.clientHeight > parseFloat(getComputedStyle(text).lineHeight)
        )
      }),
      'Long table cells should wrap within the scroll region',
    )
  }
  await tableCopy.click()
  await commandCopy.click()
  const json = message.locator('.code-block').filter({ hasText: '{"fixture":true}' })
  await json.getByRole('button', { name: '复制代码', exact: true }).click()
  const indented = message.locator('.code-block').filter({ hasText: 'indented fixture' })
  await indented.getByRole('button', { name: '复制代码', exact: true }).click()
  assert.deepEqual(await page.evaluate(() => window.fixtureCopiedText), [
    `文件\t计算值\n${path}\t'=1+1`,
    commandText + '\n',
    '{"fixture":true}\n',
    'indented fixture\n',
  ])

  await page.getByRole('switch', { name: '实时执行记录' }).click()
  for (let attempt = 0; !controls.liveSelection.activity && attempt < 40; attempt++)
    await page.waitForTimeout(50)
  assert.ok(controls.liveSelection.activity)
  const diff = '@@ -1 +1 @@\n-old fixture\n+new fixture'
  sendLiveFrame(controls, true, [turn({ text: first + remainder })], {
    turnId: 'turn',
    items: [
      {
        id: 'markdown-command',
        type: 'commandExecution',
        status: 'inProgress',
        text: commandText,
        output: '模拟命令输出',
      },
      { id: 'markdown-diff', type: 'fileChange', status: 'completed', text: 'fixture.txt', output: diff },
    ],
  })
  const tool = page.locator('.tool-item').filter({ hasText: '模拟命令输出' })
  await tool.getByRole('button', { name: '复制命令', exact: true }).click()
  await tool.getByRole('button', { name: '复制输出', exact: true }).click()
  await page.getByRole('button', { name: '复制差异', exact: true }).click()
  assert.deepEqual(await page.evaluate(() => window.fixtureCopiedText.slice(-3)), [
    commandText,
    '模拟命令输出',
    diff,
  ])
  sendLiveFrame(controls, false, [turn({ text: first + remainder }, 'completed')])
  await json.locator('code.language-json .hljs-attr').waitFor()
  await message.locator('code.language-javascript .hljs-string').waitFor()
  await message
    .locator('code.language-typescript .hljs-keyword')
    .filter({ hasText: /^interface$/ })
    .waitFor()
  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: 800 })
    await message.locator('[data-math-formula="inline"] .katex-html .msupsub').waitFor()
    await message.locator('[data-math-formula="display"] .katex-display').waitFor()
    assert.ok(
      await page.evaluate(async () => {
        const faces = await document.fonts.load('16px KaTeX_Main')
        return faces.length > 0 && faces.every((face) => face.status === 'loaded')
      }),
    )
    assert.equal(await message.locator('.rc-math-source math').count(), 3)
    assert.equal(await message.locator('.rc-math-source a').count(), 0)
    assert.equal(await message.locator('[data-rendered="fallback"]').textContent(), '$x^{$')
  }
  await verifyLinks()
  assert.equal(await message.count(), 1)
}
