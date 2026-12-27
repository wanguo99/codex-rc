import { active, assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'
import { mountPlan } from './refresh-plan-mount.mjs'
const show = (p, text, streaming = false) => mount(p, 'MessageContent.vue', { text, streaming })
const fence = (language, code) => '~~~' + language + '\n' + code + '\n~~~'
const table = (n, columns = 8) => {
  const row = (value) => '|' + Array(columns).fill(value).join('|') + '|'
  return [row('列'), row('---'), ...Array.from({ length: n }, (_, i) => row('格' + i))].join('\n')
}
const watchClipboard = async (p) =>
  p.evaluate(() => {
    window.copies = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (text) => copies.push(text) },
    })
  })

test('W13 段落、层级、图片替代文本和四种链接入口在同一块中仍保留语义', async (t) => {
  const p = await component(t)
  const text = [
    ...Array.from({ length: 6 }, (_, i) => '#'.repeat(i + 1) + ' 标题' + (i + 1)),
    '> **强调** 与 *斜体* ~~划掉~~\n> 第二行',
    '---',
    '3. 起点\n4. 终点',
    '- 圆点',
    '<section>原文</section>',
    '![图注](https://picture.invalid/item) ![](https://picture.invalid/empty)',
    '[站点](https://link.invalid/page "说明") <http://doc.invalid> [引用][文档] [简写]',
    '[文档]: https://ref.invalid',
    '[简写]: https://short.invalid',
    'https://bare.invalid [相对](./file) [文件](file:///sample) 文本',
  ].join('\n\n')
  let external = 0
  p.on('request', (r) => {
    if (r.url().includes('.invalid')) external++
  })
  await show(p, text)
  const root = p.locator('.markdown-body')
  // CHECK rend-structure
  assert.deepEqual(
    await root.getByRole('heading').allTextContents(),
    Array.from({ length: 6 }, (_, i) => '标题' + (i + 1)),
  )
  assert.equal(await root.locator('blockquote :is(strong,em,s,br)').count(), 4)
  assert.equal(await root.locator('hr').count(), 1)
  assert.equal(await root.locator('ol').getAttribute('start'), '3')
  assert.equal(await root.locator('ul li').innerText(), '圆点')
  // CHECK rend-html
  assert.equal(await root.locator('section,img').count(), 0)
  assert.match(await root.innerText(), /<section>原文<\/section>/)
  assert.match(await root.innerText(), /图注 \[图片\]/)
  assert.equal(await root.getByRole('link').count(), 4)
  await p.evaluate(() => {
    window.opened = []
    document.addEventListener('click', (e) => {
      const a = e.target.closest('a')
      if (!a) return
      e.preventDefault()
      window.opened.push([a.href, a.target, a.rel])
    })
  })
  for (const a of await root.getByRole('link').all()) await a.click()
  // CHECK rend-links
  assert.deepEqual(
    await p.evaluate(() => opened),
    [
      'https://link.invalid/page',
      'http://doc.invalid/',
      'https://ref.invalid/',
      'https://short.invalid/',
    ].map((h) => [h, '_blank', 'noopener noreferrer']),
  )
  assert.equal(external, 0)
})

test('W13 代码着色的语言、别名、长度边界和所有 Shell 标题', async (t) => {
  const p = await component(t)
  const sources = {
    python: 'def f(): return True',
    javascript: 'const title = "hello"',
    typescript: 'interface State { x:number }',
    bash: 'echo "$HOME"',
    json: '{"x":true}',
    xml: '<section>text</section>',
    css: '.box {color:red}',
    sql: 'SELECT a FROM b',
  }
  const aliases = { js: 'javascript', ts: 'typescript', sh: 'bash', shell: 'bash', zsh: 'bash', html: 'xml' }
  const commands = ['bash', 'sh', 'shell', 'zsh', 'fish', 'console', 'powershell', 'pwsh', 'cmd', 'bat']
  const names = Array.from(
    new Set([...Object.keys(sources), ...Object.keys(aliases), ...commands, 'unknown', '']),
  )
  const text = names.map((name) => fence(name, sources[aliases[name] || name] ?? '原样文本')).join('\n\n')
  await show(p, text)
  const blocks = p.locator('.code-block')
  // CHECK rend-language
  assert.deepEqual(
    await blocks.locator('.code-header span').allTextContents(),
    names.map((x) => x || '代码'),
  )
  for (const [i, lang] of names.entries()) {
    const block = blocks.nth(i)
    // CHECK rend-lang-name
    assert.equal(
      await block.locator('button').getAttribute('aria-label'),
      commands.includes(lang) ? '复制命令' : '复制代码',
    )
    const highlights = await block.locator('code span[class^=hljs]').count()
    if (lang in sources || lang in aliases) assert.ok(highlights > 0, lang)
    if (['', 'unknown'].includes(lang)) assert.equal(highlights, 0)
  }
  const lengths = [11999, 12000]
  await patch(p, { text: lengths.map((n) => fence('ts', 'const x=1'.padEnd(n, ' '))).join('\n\n') })
  // CHECK rend-longcode
  assert.deepEqual(
    await blocks.evaluateAll((nodes) =>
      nodes.map((n) => [n.querySelector('code').textContent.length, !!n.querySelector('code span')]),
    ),
    [
      [12000, true],
      [12001, false],
    ],
  )
  await patch(p, { text: fence('sql', 'SELECT 1 ' + 'a'.repeat(1000)) })
  assert.ok(
    await p.locator('pre').evaluate((el) => {
      el.scrollLeft = 100
      return getComputedStyle(el).overflowX === 'auto' && el.scrollLeft > 0
    }),
  )
})

test('W13 代码、命令和表格复制互不串扰，失败可读，超时还原原来的无障碍名称', async (t) => {
  const p = await component(t)
  await watchClipboard(p)
  await show(p, [fence('python', 'pass'), fence('fish', 'echo hello'), table(1)].join('\n\n'))
  const buttons = p.locator('[data-copy-code],[data-copy-table]')
  for (const el of await buttons.all()) await el.click()
  // CHECK rend-copied
  assert.deepEqual(await buttons.evaluateAll((els) => els.map((el) => el.ariaLabel)), [
    '已复制代码',
    '已复制命令',
    '已复制表格',
  ])
  assert.equal(await p.evaluate(() => copies.length), 3)
  await p.evaluate(() => {
    navigator.clipboard.writeText = async () => {
      throw Error('fixture')
    }
    document.execCommand = () => false
  })
  for (const el of await buttons.all()) await el.click()
  // CHECK rend-no-copy
  assert.deepEqual(await buttons.evaluateAll((els) => els.map((el) => el.ariaLabel)), [
    '复制代码失败',
    '复制命令失败',
    '复制表格失败',
  ])
  await button(p, '复制表格').waitFor()
  assert.deepEqual(await buttons.allInnerTexts(), ['复制', '复制', '复制表格'])
})

test('W13 公式的数量上限、行内空白限制、非法表达式和转义字符保留源码', async (t) => {
  const p = await component(t, phone)
  const literal = [
    '$ x$',
    '$x $',
    '$x$2',
    '$x\ny$',
    '\\$x$',
    '$' + 'x'.repeat(2001) + '$',
    '$$缺少闭合',
    '$空',
    String.fromCharCode(96) + '$x$' + String.fromCharCode(96),
  ]
  await show(p, literal.join('\n\n'))
  // CHECK rend-math-raw
  assert.equal(await p.locator('[data-math-formula]').count(), 0)
  assert.equal(
    await p.evaluate(
      () => performance.getEntriesByType('resource').filter((x) => x.name.includes('mathRenderer')).length,
    ),
    0,
  )
  const batch = Array.from({ length: 21 }, (_, i) => '$x_{' + i + '}$')
  await patch(p, { text: batch.join(' ') })
  await p.waitForFunction(() => document.querySelectorAll('[data-rendered=true]').length === 20)
  // CHECK rend-math-20
  assert.equal(await p.locator('[data-math-formula]:not([data-rendered])').textContent(), batch.at(-1))
  await patch(p, { text: '$$ a +\n b $$\n\n$\\unknownCommand{x}$\n\n$y\\$x$' })
  await p.locator('[data-rendered=fallback]').waitFor()
  // CHECK rend-math-reject
  assert.equal(await p.locator('.katex-display').count(), 1)
  assert.equal(await p.locator('[data-rendered=fallback]').innerText(), '$\\unknownCommand{x}$')
  assert.equal(await p.locator('[data-rendered=true]').count(), 2)
})

test('W13 按需数学模块不可用时仍能直接阅读原公式', async (t) => {
  const p = await component(t)
  let attempted = 0
  await p.route('**/src/mathRenderer.ts*', (r) => {
    attempted++
    return r.abort()
  })
  await show(p, '$x+1$')
  await tick(p)
  // CHECK rend-no-math
  assert.equal(attempted, 1)
  assert.equal(await p.locator('[data-math-formula]').innerText(), '$x+1$')
  assert.equal(await p.locator('math').count(), 0)
})

test('W13 宽表格随容器变化，阅读窗口快照、ESC、关闭按钮、遮罩、恢复焦点', async (t) => {
  const p = await component(t, phone)
  await watchClipboard(p)
  await show(p, table(45))
  const open = button(p, '阅读表格')
  const dialog = p.getByRole('dialog', { name: '表格阅读' })
  const close = button(dialog, '关闭表格阅读')
  const scroll = p.getByRole('region', { name: '消息表格' })
  await open.waitFor()
  await scroll.focus()
  // CHECK rend-table-width
  await active(scroll)
  await p.setViewportSize({ width: 1250, height: 860 })
  await gone(open)
  await p.setViewportSize({ width: 320, height: 640 })
  await open.tap()
  // CHECK rend-table-open
  await active(close)
  assert.equal(await dialog.locator('tr').count(), 46)
  assert.equal(await dialog.getByRole('columnheader').count(), 8)
  const region = p.getByRole('region', { name: '表格，可双向滚动' })
  await region.focus()
  await region.press('PageDown')
  await p.waitForFunction(() => document.querySelector('.table-reader-scroll').scrollTop > 0)
  // CHECK rend-table-scroll
  assert.equal(
    await region
      .locator('th')
      .first()
      .evaluate((el) => getComputedStyle(el).position),
    'sticky',
  )
  await button(dialog, '复制表格 TSV').tap()
  // CHECK rend-table-copy
  await button(dialog, '已复制 TSV').waitFor()
  assert.equal(await p.evaluate(() => copies[0].split('\n').length), 46)
  await p.keyboard.press('Escape')
  // CHECK rend-table-escape
  await gone(dialog)
  await active(open)
  await open.click()
  await close.click()
  // CHECK rend-table-close
  await gone(dialog)
  await active(open)
  await open.tap()
  await p.locator('.modal-scrim').tap({ position: { x: 2, y: 2 } })
  // CHECK rend-table-backdrop
  await gone(dialog)
  await active(open)
  await open.click()
  await patch(p, { text: table(2) })
  // CHECK rend-table-snapshot
  assert.equal(await dialog.locator('tr').count(), 46)
  assert.equal(await scroll.locator('tr').count(), 3)
  await close.click()
  await gone(dialog)
})

test('W13 对话表格复制全部行，阅读弹窗只复制前 1000 行，危险前缀仅作文本', async (t) => {
  const p = await component(t, phone)
  await watchClipboard(p)
  await show(p, table(1001, 6))
  await button(p, '复制表格').click()
  await button(p, '阅读表格').click()
  await p.getByText('表格过长，此处仅展示前 1000 行。').waitFor()
  await button(p, '复制表格 TSV').click()
  await button(p, '已复制 TSV').waitFor()
  // CHECK rend-table-limit
  assert.deepEqual(await p.evaluate(() => copies.map((text) => text.split('\n').length)), [1002, 1000])
  const value = await p.evaluate(async () => {
    const { tableTsv } = await import('/src/tableClipboard.ts')
    return tableTsv([['=1', '  +2', '-3', '@4', 'x\ty\nz\r\na'], ['普通文本']])
  })
  // CHECK rend-table-format
  assert.equal(value, "'=1\t'  +2\t'-3\t'@4\tx y z a\n普通文本")
  await p.evaluate(() => {
    navigator.clipboard.writeText = async () => {
      throw Error('fixture')
    }
    document.execCommand = () => false
  })
  await button(p, '已复制 TSV').click()
  // CHECK rend-table-copy-fail
  await button(p, '复制表格 TSV').waitFor()
})

test('W13 工作计划的新旧方案、计划与目标中的采纳快照都使用同一富文本控件', async (t) => {
  const p = await component(t, phone)
  await watchClipboard(p)
  const rich = (title) => ({
    revision: title,
    text: [
      '# ' + title,
      table(1),
      fence('sh', 'echo ' + title),
      fence('sql', 'select 1'),
      '[链接](https://docs.invalid)',
    ].join('\n\n'),
  })
  const thread = { attached: true, flags: [], status: 'idle' }
  const adoptedProposal = rich('已采用')
  const check = async (section, title) => {
    await section.getByRole('heading', { name: title }).waitFor()
    await button(section, '复制命令').click()
    await button(section, '复制代码').click()
    await button(section, '复制表格').click()
    await button(section, '阅读表格').click()
    await button(p, '关闭表格阅读').click()
    assert.equal(await section.getByRole('link').getAttribute('rel'), 'noopener noreferrer')
    assert.equal(await p.evaluate(() => copies.at(-3)), 'echo ' + title + '\n')
  }
  await mountPlan(p, {
    thread,
    busy: false,
    data: { proposal: rich('新方案内容'), adoptedProposal },
  })
  const latest = p.locator('details').first()
  // CHECK rend-plan-latest
  await check(latest, '新方案内容')
  await patch(p, { data: { proposal: rich('存档方案内容'), proposalPending: true, adoptedProposal } })
  // CHECK rend-plan-prev
  await check(latest, '存档方案内容')
  const adopted = p.locator('details').last()
  await adopted.locator('summary').click()
  // CHECK rend-plan-used
  await check(adopted, '已采用')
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
  await p.locator('details summary').click()
  // CHECK rend-goal-used
  await check(p.locator('details'), '已采用')
})

test('W13 合成的原生 plan 项可使用保留渲染分支，主线已把它投影为回复', async (t) => {
  const p = await component(t)
  await mount(p, 'ChatItem.vue', { item: { type: 'plan', id: 'raw', text: '# 合成方案' } })
  const details = p.locator('details.tool-item')
  await details.locator('summary').click()
  assert.equal(await details.locator('pre').innerText(), '# 合成方案')
  assert.equal(await details.locator('h1').innerText(), '合成方案')
  await patch(p, { inlineActivity: true })
  assert.equal(await p.locator('.tool-item-inline pre').count(), 0)
  assert.equal(await p.locator('.tool-item-inline h1').innerText(), '合成方案')
  await patch(p, { inlineActivity: false, item: { type: 'agentMessage', id: 'raw', text: '# 合成方案' } })
  // CHECK rend-plan-fallback
  assert.equal(await p.locator('.message.agent h1').innerText(), '合成方案')
  assert.equal(await p.locator('.tool-item').count(), 0)
})

test('W13 公式渲染完成触发表宽复核，超宽独立公式可在自身区域滚动', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(() => {
    const toggle = DOMTokenList.prototype.toggle
    window.checks = []
    DOMTokenList.prototype.toggle = function (...args) {
      if (args[0] === 'wide-table') window.checks.push(document.querySelectorAll('math').length)
      return toggle.apply(this, args)
    }
  })
  await show(p, table(1) + '\n\n$$' + 'x+'.repeat(90) + 'y$$')
  const formula = p.locator('[data-math-formula="display"][data-rendered="true"]')
  await formula.waitFor()
  await tick(p)
  // CHECK rend-math-width
  assert.deepEqual(await p.evaluate(() => [...new Set(window.checks)]), [0, 1])
  // CHECK rend-math-scroll
  assert.ok(
    await formula.evaluate((el) => {
      el.scrollLeft = 100
      return getComputedStyle(el).overflowX === 'auto' && el.scrollLeft > 0
    }),
  )
})
