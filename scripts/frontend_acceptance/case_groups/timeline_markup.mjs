import { check } from './check.mjs'

export async function structure(p, root, external) {
  const paragraph = 'W13-044',
    headings = 'W13-045',
    numbered = 'W13-046',
    bullets = 'W13-047',
    quoted = 'W13-048',
    strong = 'W13-049',
    italic = 'W13-050',
    strike = 'W13-051',
    line = 'W13-052'
  const quote = root.locator('blockquote p')
  check(
    paragraph,
    [
      await quote.locator('br').count(),
      (await quote.innerText())
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean),
    ],
    [1, ['强调 与 斜体 划掉', '第二行']],
  )
  check(
    headings,
    await root.getByRole('heading').evaluateAll((nodes) => nodes.map((h) => [h.tagName, h.textContent])),
    [1, 2, 3, 4, 5, 6].map((i) => ['H' + i, '标题' + i]),
  )
  check(
    numbered,
    [await root.locator('ol').getAttribute('start'), await root.locator('ol li').allTextContents()],
    ['3', ['起点', '终点']],
  )
  check(bullets, await root.locator('ul li').allTextContents(), ['圆点'])
  check(quoted, [await quote.count(), (await quote.textContent()).includes('第二行')], [1, true])
  check(strong, await quote.locator('strong').allTextContents(), ['强调'])
  check(italic, await quote.locator('em').allTextContents(), ['斜体'])
  check(strike, await quote.locator('s').allTextContents(), ['划掉'])
  check(line, [await root.locator('hr').count(), await root.locator('hr').isVisible()], [1, true])
  const html = 'W13-054',
    alt = 'W13-055',
    empty = 'W13-056',
    plain = 'W13-061'
  const text = await root.innerText()
  check(html, [text.includes('<section>原文</section>'), await root.locator('section').count()], [true, 0])
  check(alt, [text.includes('图注'), await root.locator('img').count(), external], [true, 0, 0])
  check(empty, [text.includes('[图片]'), text.includes('picture.invalid')], [true, false])
  const opened = await p.evaluate(() => window.opened)
  for (const [i, [id, link, label]] of [
    ['W13-057', 'https://link.invalid/page', '站点'],
    ['W13-058', 'http://doc.invalid/', 'http://doc.invalid'],
    ['W13-059', 'https://ref.invalid/', '引用'],
    ['W13-060', 'https://short.invalid/', '简写'],
  ].entries()) {
    check(
      id,
      [await root.getByRole('link').nth(i).innerText(), opened[i]],
      [label, [link, '_blank', 'noopener noreferrer']],
    )
  }
  check(
    plain,
    [
      text.includes('https://bare.invalid'),
      await root.locator('a[href*="bare"],a[href^="file:"],a[href^="."]').count(),
    ],
    [true, 0],
  )
}
export async function language(block, lang, sources, aliases, highlights) {
  const id = {
    python: 'W13-064',
    javascript: 'W13-065',
    typescript: 'W13-066',
    bash: 'W13-067',
    json: 'W13-068',
    xml: 'W13-069',
    css: 'W13-070',
    sql: 'W13-071',
  }[aliases[lang] ?? lang]
  const raw = 'W13-073',
    label = 'W13-074'
  const code = await block.locator('code').textContent()
  if (id) {
    check(
      id,
      [highlights > 0, code, await block.locator('.code-header span').innerText()],
      [true, sources[aliases[lang] ?? lang] + '\n', lang],
    )
  } else if (!lang || lang === 'unknown') {
    check(raw, [highlights, code], [0, '原样文本\n'])
  }
  const shell = /^(bash|sh|shell|zsh|fish|console|powershell|pwsh|cmd|bat)$/i.test(lang)
  check(
    label,
    [
      await block.locator('button').getAttribute('aria-label'),
      await block.locator('.code-header span').innerText(),
    ],
    [shell ? '复制命令' : '复制代码', lang || '代码'],
  )
}
export async function length(blocks) {
  const id = 'W13-073'
  check(
    id,
    await blocks
      .locator('code')
      .evaluateAll((nodes) =>
        nodes.map((c) => [
          c.textContent.length,
          c.textContent.startsWith('const x=1'),
          !!c.querySelector('span'),
        ]),
      ),
    [
      [12000, true, true],
      [12001, true, false],
    ],
  )
}
export async function stream(p, blocks, patch, watchClipboard, fence) {
  const long = 'W13-075',
    indented = 'W13-063',
    copy = 'W13-078',
    later = 'W13-072',
    same = 'W13-038',
    shell = 'W13-074'
  check(
    long,
    await p
      .locator('pre')
      .evaluate((el) => [
        el.scrollLeft > 0,
        el.scrollWidth > el.clientWidth,
        el.textContent.includes('a'.repeat(1000)),
      ]),
    [true, true, true],
  )
  await watchClipboard(p)
  const input = '    first line\n      indented\n\n' + fence('TS', 'const value = 42') + '\n\n[文档][ref]'
  await patch(p, { text: input, streaming: true })
  const first = blocks.first(),
    code = blocks.nth(1).locator('code')
  check(
    indented,
    [
      await first.locator('.code-header span').innerText(),
      await first.locator('button').getAttribute('aria-label'),
      await first.locator('code').textContent(),
    ],
    ['代码', '复制代码', 'first line\n  indented\n'],
  )
  await first.locator('button').click()
  check(copy, await p.evaluate(() => window.copies), ['first line\n  indented\n'])
  check(later, [await code.locator('span').count(), await code.textContent()], [0, 'const value = 42\n'])
  await first.locator('button').focus()
  await first.locator('button').evaluate((el) => (window.originalButton = el))
  await patch(p, { text: input + '\n\n[ref]: https://reference.invalid/\n\n' + fence('PwSh', 'echo sample') })
  check(
    same,
    [
      await first
        .locator('button')
        .evaluate((el) => el === window.originalButton && el === document.activeElement),
      await p.getByRole('link', { name: '文档' }).getAttribute('href'),
    ],
    [true, 'https://reference.invalid/'],
  )
  check(shell, await blocks.last().locator('button').getAttribute('aria-label'), '复制命令')
  await patch(p, { streaming: false })
  check(
    later,
    [(await code.locator('span').count()) > 0, await code.textContent()],
    [true, 'const value = 42\n'],
  )
}
export async function copied(p, buttons) {
  const code = 'W13-077',
    cmd = 'W13-076',
    ok = 'W13-091'
  const clips = await p.evaluate(() => window.copies)
  check(cmd, clips[1], 'echo hello\n')
  check(code, clips[0], 'pass\n')
  check(ok, await buttons.evaluateAll((nodes) => nodes.map((n) => [n.textContent, n.ariaLabel])), [
    ['已复制', '已复制代码'],
    ['已复制', '已复制命令'],
    ['已复制', '已复制表格'],
  ])
}
export async function failed(p, buttons) {
  const id = 'W13-092'
  check(
    id,
    [
      await p.evaluate(() => window.copies.length),
      await buttons.evaluateAll((nodes) => nodes.map((n) => [n.textContent, n.ariaLabel])),
    ],
    [
      3,
      [
        ['复制失败', '复制代码失败'],
        ['复制失败', '复制命令失败'],
        ['复制失败', '复制表格失败'],
      ],
    ],
  )
}
export async function expired(buttons) {
  const id = 'W13-093'
  check(id, await buttons.evaluateAll((nodes) => nodes.map((n) => [n.textContent, n.ariaLabel])), [
    ['复制', '复制代码'],
    ['复制', '复制命令'],
    ['复制表格', '复制表格'],
  ])
}
const resources = (p) =>
  p.evaluate(
    () => performance.getEntriesByType('resource').filter((r) => r.name.includes('mathRenderer')).length,
  )
export async function literal(p, literal) {
  const inline = 'W13-094',
    limit = 'W13-096',
    load = 'W13-097'
  const main = p.locator('.markdown-body'),
    raw = await main.textContent()
  check(
    inline,
    [
      await main.locator('[data-math-formula]').count(),
      await main.locator('code').textContent(),
      ...literal.slice(0, 3).map((s) => raw.includes(s)),
    ],
    [0, '$x$', true, true, true],
  )
  check(
    limit,
    [raw.includes(literal[5]), raw.includes(literal[6]), raw.includes(literal[7])],
    [true, true, true],
  )
  check(load, await resources(p), 0)
}
export async function math(p, batch) {
  const id = 'W13-097',
    inline = 'W13-094'
  check(
    id,
    [
      await resources(p),
      await p.locator('.katex math').count(),
      await p.locator('[data-rendered=true]').count(),
    ],
    [1, 20, 20],
  )
  check(
    inline,
    [
      await p.locator('[data-math-formula]').count(),
      await p.locator('[data-math-formula]').last().textContent(),
    ],
    [21, batch[20]],
  )
}
export async function fallback(p) {
  const id = 'W13-100'
  check(
    id,
    [
      await p.locator('[data-rendered=fallback]').textContent(),
      await p.locator('math').count(),
      await p.locator('.katex-display').count(),
    ],
    ['$\\unknownCommand{x}$', 2, 1],
  )
}
export async function missing(p, attempted) {
  const id = 'W13-101'
  check(
    id,
    [attempted, await p.locator('[data-math-formula]').textContent(), await p.locator('.katex').count()],
    [1, '$x+1$', 0],
  )
}
