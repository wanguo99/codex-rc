import { check } from './check.mjs'

const group = (tag) => ({ 新方案: 0, 上次方案: 0, 计划采纳: 1, 目标采纳: 2 })[tag]
const focused = (loc) => loc.evaluate((el) => el === document.activeElement)
export async function rich(p, section, index) {
  const body = ['W13-039', 'W13-040', 'W13-041', 'W13-042'][index]
  const command = ['W13-079', 'W13-079', 'W13-080', 'W13-081'][index]
  const title = ['新方案内容', '存档方案内容', '已采用', '已采用'][index]
  check(
    body,
    [
      await section.locator('h1').innerText(),
      await section.locator('.code-block').count(),
      await section.locator('table tr').count(),
      await section.getByRole('link').getAttribute('href'),
    ],
    [title, 2, 2, 'https://docs.invalid'],
  )
  check(
    command,
    [await p.evaluate(() => window.copies.at(-3)), await section.locator('pre code').first().textContent()],
    ['echo ' + title + '\n', 'echo ' + title + '\n'],
  )
}
export async function code(p, area, tag) {
  const id = ['W13-082', 'W13-083', 'W13-084'][group(tag)]
  check(
    id,
    [
      await area.locator('h1').innerText(),
      await p.evaluate(() => window.copies.at(-1)),
      await area.getByRole('button', { name: '已复制代码' }).count(),
    ],
    [tag, 'select ' + tag + '\n', 1],
  )
}
export async function tsv(p, tag) {
  const id = ['W13-085', 'W13-086', 'W13-087'][group(tag)]
  check(
    id,
    await p.evaluate(() =>
      window.copies
        .at(-1)
        .split('\n')
        .map((s) => s.split('\t')),
    ),
    [Array(8).fill('列'), Array(8).fill(tag)],
  )
}
export async function snapshot(table, tag) {
  const id = ['W13-088', 'W13-089', 'W13-090'][group(tag)]
  check(
    id,
    [
      await table.locator('th').allTextContents(),
      await table.locator('td').allTextContents(),
      await table.getByRole('button', { name: '关闭表格阅读' }).isVisible(),
    ],
    [Array(8).fill('列'), Array(8).fill(tag), true],
  )
}
export async function source(area, tag, source, thumbnail) {
  const id = ['W13-155', 'W13-156', 'W13-157'][group(tag)]
  const raw = area.locator('.flowchart-slot ~ pre code')
  check(
    id,
    [await raw.isVisible(), await raw.textContent(), await thumbnail.isVisible(), source],
    [true, 'A[' + tag + '] --> B[完成]\n', false, 'A[' + tag + '] --> B[完成]\n'],
  )
  await area.locator('.chart-thumbnail svg').evaluate((el) => (window.lastThumbnail = el))
}
export async function copied(p, tag) {
  const id = ['W13-161', 'W13-162', 'W13-163'][group(tag)]
  check(id, await p.evaluate(() => window.copies.at(-1)), 'A[' + tag + '] --> B[完成]\n')
}
export async function preview(area, tag, thumbnail) {
  const id = ['W13-158', 'W13-159', 'W13-160'][group(tag)]
  check(
    id,
    [
      await area.locator('.flowchart-slot ~ pre').isVisible(),
      await thumbnail.isVisible(),
      await area.locator('.chart-thumbnail svg').evaluate((el) => el === window.lastThumbnail),
    ],
    [false, true, true],
  )
}
export async function expanded(reader, tag, preview) {
  const id = (preview ? ['W13-167', 'W13-168', 'W13-169'] : ['W13-164', 'W13-165', 'W13-166'])[group(tag)]
  check(
    id,
    [
      await reader.isVisible(),
      (await reader.locator('svg').textContent()).includes(tag),
      await reader.getByRole('region', { name: '流程图，可双向滚动' }).count(),
    ],
    [true, true, 1],
  )
  const forward = 'W13-179',
    backward = 'W13-180'
  const region = reader.getByRole('region'),
    first = reader.locator('button:enabled').first()
  await region.focus()
  await region.press('Tab')
  check(forward, await focused(first), true)
  await first.press('Shift+Tab')
  check(backward, await focused(region), true)
}
export async function closed(reader, opener, area, tag) {
  const close = 'W13-181',
    focus = 'W13-184'
  check(
    close,
    [
      await reader.count(),
      await area.locator('.chart-thumbnail').isVisible(),
      (await area.locator('.chart-thumbnail svg').textContent()).includes(tag),
    ],
    [0, true, true],
  )
  check(focus, [await focused(opener), await opener.isVisible()], [true, true])
}
