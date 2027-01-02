import { check } from './check.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const focused = (node) => node.evaluate((el) => el === document.activeElement)
const selected = (p) => p.evaluate(() => [reads.slice(-2), calls.at(-1), writes.length])

export async function opened(dialog, close) {
  check(
    'W11-005',
    [
      await focused(close),
      await dialog.getByText('选择工作目录', { exact: true }).isVisible(),
      await close.isEnabled(),
    ],
    [true, true, true],
  )
}
export async function reverse(close, confirm) {
  check(
    'W11-007',
    [await focused(close), await focused(confirm), await confirm.isEnabled()],
    [false, true, true],
  )
}
export async function forward(close, confirm) {
  check(
    'W11-006',
    [await focused(confirm), await focused(close), await close.isEnabled()],
    [false, true, true],
  )
}
export async function reopened(way, search, selected, calls, writes) {
  if (way !== 'close') return
  check(
    'W11-002',
    [await search.inputValue(), await selected.count(), calls, writes.length],
    ['', 0, ['GET', 'GET'], 0],
  )
}
export async function recover(p, name) {
  const [id, target, path] = {
    替代: ['W11-098', 'path-替代', '替代'],
    起点: ['W11-099', 'path-起点', '起点'],
    返回上级目录: ['W11-100', 'path-中间', '中间'],
    主目录: ['W11-101', null, '默认'],
    默认: ['W11-102', 'path-默认', '默认'],
  }[name]
  check(
    id,
    [
      await selected(p),
      await p.getByLabel('当前目录').innerText(),
      await button(p, '重试').count(),
      await button(p, '新建目录').isEnabled(),
    ],
    [
      [
        [
          ['path-缺失', null],
          [target, null],
        ],
        ['select', { directoryId: '/' + path, directoryToken: 'choice-' + path }],
        0,
      ],
      '/' + path,
      0,
      true,
    ],
  )
}
export async function retry(p) {
  await button(p, '缺失').tap()
  await button(p, '重试').tap()
  await p.waitForFunction(() => reads.length === 13)
  await p.getByText('模拟读取失败').waitFor()
  check(
    'W11-076',
    [await selected(p), await button(p, '重试').isEnabled(), await button(p, '新建目录').isDisabled()],
    [
      [
        [
          ['path-缺失', null],
          ['path-缺失', null],
        ],
        ['select', null],
        0,
      ],
      true,
      true,
    ],
  )
}
export async function dots(p, hidden) {
  const item = button(p, '.点目录')
  const counts = () => p.evaluate(() => [reads.length, writes.length])
  await hidden.uncheck()
  check(
    'W11-065',
    [
      await item.count(),
      await hidden.isChecked(),
      await p.getByLabel('当前目录').innerText(),
      await counts(),
    ],
    [0, false, '/等待', [2, 0]],
  )
  await hidden.check()
  check(
    'W11-064',
    [
      await item.isVisible(),
      await item.isEnabled(),
      await p.getByLabel('当前目录').innerText(),
      await counts(),
    ],
    [true, true, '/等待', [2, 0]],
  )
}
export async function historyForward(p, picker, dialog, reads, writes) {
  check(
    'W11-107',
    [
      await p.evaluate(() => history.state?.directoryPicker),
      await picker.count(),
      await dialog.isVisible(),
      await button(dialog, '工作目录').innerText(),
      await button(dialog, '创建会话').isDisabled(),
      reads,
      writes.length,
    ],
    [true, 0, true, '请选择目录', true, 1, 0],
  )
}
