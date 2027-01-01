import { check } from './check.mjs'

const kind = (mode) => (mode === 'inline' ? 0 : mode === 'historical' ? 1 : 2)
const calls = (p) => p.evaluate(() => window.callsByPage)
const button = (loc, name) => loc.getByRole('button', { name, exact: true })
const focused = (loc) => loc.evaluate((el) => document.activeElement === el)
export async function first(p, mode, root) {
  const id = ['W14-034', 'W14-035', 'W14-036'][kind(mode)]
  check(
    id,
    [
      await calls(p),
      await root.getByRole('alert').innerText(),
      await button(root, '重试').isEnabled(),
      await root.locator('.tool-item').count(),
    ],
    [[null], '合成读取失败', true, 0],
  )
}
export async function retry(p, mode, root) {
  const id = ['W14-042', 'W14-043', 'W14-044'][kind(mode)]
  check(
    id,
    [await calls(p), await root.getByRole('status').innerText(), await root.getByRole('alert').count()],
    [[null, null], '正在加载执行记录…', 0],
  )
}
export async function pages(p, mode, groups) {
  const id = ['W14-042', 'W14-043', 'W14-044'][kind(mode)]
  check(
    id,
    [await calls(p), await groups.count(), await button(p, '加载更早执行记录').isEnabled()],
    [[null, null], 4, true],
  )
}
export async function collapsed(groups) {
  const id = 'W14-099'
  check(
    id,
    await groups.evaluateAll((items) =>
      items.map((node) => [
        node.localName,
        node.open,
        !!node.querySelector('summary .tool-type'),
        !!node.querySelector('summary .tool-state'),
        node.querySelector('.tool-preview').textContent,
      ]),
    ),
    ['echo fixture', 'fixture.txt', 'fixture/read', 'head.txt'].map((text) => [
      'details',
      false,
      true,
      true,
      text,
    ]),
  )
}
export async function entries(cmd, file, mcp) {
  const command = 'W14-079',
    change = 'W14-080',
    server = 'W14-081',
    exit = 'W14-089',
    duration = 'W14-090'
  const fields = (loc) =>
    loc.evaluate((el) =>
      ['.tool-type', '.tool-state', '.tool-content pre'].map((q) => el.querySelector(q).textContent),
    )
  check(command, await fields(cmd), ['命令执行', '已完成', 'echo fixture'])
  check(change, await fields(file), ['文件修改', '已完成', 'fixture.txt'])
  check(server, await fields(mcp), ['工具调用', '已拒绝', 'fixture/read'])
  check(exit, await cmd.getByText('退出码 0', { exact: true }).isVisible(), true)
  check(duration, await cmd.getByText('1.3 秒', { exact: true }).isVisible(), true)
}
export async function copied(p, mode) {
  const i = kind(mode)
  const ids = [
    ['W14-113', 'W14-114', 'W14-115'],
    ['W14-116', 'W14-117', 'W14-118'],
    ['W14-119', 'W14-120', 'W14-121'],
    ['W14-125', 'W14-126', 'W14-127'],
    ['W14-122', 'W14-123', 'W14-124'],
  ]
  const contents = [
    'echo fixture',
    '合成输出',
    '--- old\n+++ new\n-old\n+new\n+next',
    'fixture/read',
    'head.txt',
  ]
  const values = await p.evaluate(() => window.copies)
  for (const [step, cases] of ids.entries()) {
    check(cases[i], values[step], contents[step])
  }
}
export async function diff(file, detail) {
  const add = 'W14-094',
    remove = 'W14-095',
    green = 'W14-096',
    red = 'W14-097',
    header = 'W14-098'
  if (!detail) {
    check(
      add,
      [await file.locator('.tool-change-add').innerText(), await file.getByTitle('新增 2 行').count()],
      ['+2', 1],
    )
    check(
      remove,
      [await file.locator('.tool-change-remove').innerText(), await file.getByTitle('删除 1 行').count()],
      ['−1', 1],
    )
  }
  check(green, await file.locator('.diff-add').allTextContents(), ['+new', '+next'])
  check(red, await file.locator('.diff-delete').allTextContents(), ['-old'])
  check(
    header,
    await file
      .locator('.diff-view span')
      .evaluateAll((nodes) => nodes.slice(0, 2).map((n) => [n.textContent, n.className])),
    [
      ['--- old', ''],
      ['+++ new', ''],
    ],
  )
}
export async function dialog(mode, dialog, close, command) {
  const id = (command ? ['W14-129', 'W14-130', 'W14-131'] : ['W14-132', 'W14-133', 'W14-134'])[kind(mode)]
  const kindOfView = await dialog.evaluate((el) => [
    el.localName,
    el.matches(':modal'),
    el.querySelectorAll('.diff-add').length,
    el.querySelectorAll('.diff-delete').length,
  ])
  check(
    id,
    [await focused(close), kindOfView, await dialog.locator('pre').textContent()],
    [
      true,
      ['dialog', true, command ? 0 : 2, command ? 0 : 1],
      command ? '合成输出' : '--- old+++ new-old+new+next',
    ],
  )
  const mobile = 'W14-135',
    desktop = 'W14-136'
  const dimensions = await dialog.evaluate((el) => {
    const b = el.getBoundingClientRect()
    return [
      innerWidth < 720,
      Math.abs(b.width - (innerWidth < 720 ? innerWidth : Math.min(820, innerWidth * 0.58))) < 1,
      Math.abs(b.right - innerWidth) < 1,
      Math.abs(b.height - innerHeight) < 1,
    ]
  })
  check(dimensions[0] ? mobile : desktop, dimensions.slice(1), [true, true, true])
}
export async function closed(p, view, command) {
  const id = command ? 'W14-139' : 'W14-138',
    back = 'W14-140'
  await p.waitForFunction(() => !document.querySelector('dialog.output-review pre'))
  check(id, [await p.locator('dialog.output-review[open]').count(), await view.isEnabled()], [0, true])
  check(back, await focused(view), true)
}
export async function escape(p, list, trigger, old) {
  const id = 'W14-139',
    returnTo = 'W14-140'
  check(
    id,
    await p.evaluate(() => [window.escaped, document.querySelectorAll('dialog.output-review pre').length]),
    [0, 0],
  )
  check(returnTo, [await focused(trigger), await list.evaluate((el) => el.scrollTop)], [true, old])
}
export async function older(p, mode, root, groups) {
  const id = ['W14-045', 'W14-046', 'W14-047'][kind(mode)]
  check(
    id,
    [
      await calls(p),
      await groups.count(),
      await root.getByRole('alert').innerText(),
      await button(root, '重试').isEnabled(),
    ],
    [[null, null, 'earlier'], 4, '合成读取失败', true],
  )
}
export async function recovered(p, mode, root, groups) {
  const id = ['W14-050', 'W14-051', 'W14-052'][kind(mode)]
  check(
    id,
    [
      await calls(p),
      await groups.count(),
      await groups.first().locator('pre').first().textContent(),
      await groups.nth(1).locator('pre').first().textContent(),
      await root.getByRole('alert').count(),
    ],
    [[null, null, 'earlier', 'earlier'], 5, 'fixture/before', 'echo fixture', 0],
  )
}
export async function status(p, status) {
  const [id, expected, failed] = {
    inProgress: ['W14-082', '执行中', false],
    completed: ['W14-083', '已完成', false],
    failed: ['W14-084', '失败', true],
    declined: ['W14-085', '已拒绝', true],
    interrupted: ['W14-086', '已中断', false],
    pending: ['W14-087', '等待中', false],
    custom: ['W14-088', 'custom', false],
  }[status]
  check(
    id,
    await p.locator('.tool-state').evaluate((el) => [el.textContent, el.classList.contains('tool-failed')]),
    [expected, failed],
  )
}
export async function explore(p) {
  const read = 'W14-091',
    search = 'W14-092',
    list = 'W14-093'
  const entries = await p.locator('.tool-actions li').allInnerTexts()
  check(read, [await p.locator('.tool-type').innerText(), entries[0]], ['探索', '读取 README'])
  check(search, entries[1], '搜索 内容')
  check(list, entries.slice(2), ['列出文件 资料', '列出文件'])
  check('W14-089', await p.getByText('退出码 1', { exact: true }).isVisible(), true)
  check('W14-090', await p.getByText('0.0 秒', { exact: true }).isVisible(), true)
}
export async function expanded(p, groups, index, layout, done) {
  const i = layout === 'inlineOutput' ? 0 : 1
  const id = (done ? ['W14-111', 'W14-112'] : index ? ['W14-109', 'W14-110'] : ['W14-107', 'W14-108'])[i]
  const actual = await p.evaluate(() => window.readArgs.at(-1))
  check(
    id,
    [actual, await groups.nth(index).locator('pre').first().textContent()],
    [[index ? 'patch' : 'cmd', 'text', done ? 3 : 0], done ? '上半段下半段' : '上半段'],
  )
}
export async function watch(first) {
  await first.evaluate((el) => {
    el.addEventListener('keydown', (e) => (window.summaryIntent = e.key))
    el.addEventListener('pointerdown', () => (window.summaryIntent = 'click'))
  })
}
export async function summary(rows, open) {
  const action = await rows.first().evaluate(() => window.summaryIntent)
  const click = 'W14-100',
    enter = 'W14-101',
    close = 'W14-104'
  if (!open && action !== 'Enter') return
  if (action !== 'Enter' && action !== 'click') return
  const id = !open ? close : action === 'Enter' ? enter : click
  check(
    id,
    [
      await rows.evaluateAll((nodes) => nodes.map((n) => n.open)),
      await button(rows.first(), '复制输出').isVisible(),
      await button(rows.nth(1), '复制输出').isVisible(),
    ],
    [[open, true], open, true],
  )
}
export async function alternative(p, mode, rows, retry) {
  const id = ['W14-160', 'W14-161', 'W14-162'][kind(mode)]
  check(
    id,
    [
      await p.evaluate(() => window.reads),
      await rows.evaluateAll((nodes) => nodes.map((n) => n.querySelector('pre').textContent)),
      await retry.count(),
    ],
    [[null, 'more', 'more'], ['早期执行项', '当前执行项'], 0],
  )
}
export async function offline(p, mode, rows, earlier, retry) {
  const id = ['W14-163', 'W14-164', 'W14-165'][kind(mode)]
  check(
    id,
    [
      await p.evaluate(() => window.reads),
      await rows.count(),
      await rows.first().locator('pre').first().textContent(),
      await earlier.isDisabled(),
      await retry.isDisabled(),
    ],
    [[null, 'more', 'more', null, 'more'], 1, '当前执行项', true, true],
  )
}
