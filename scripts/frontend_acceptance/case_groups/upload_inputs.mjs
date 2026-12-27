import { check } from './check.mjs'

const names = (files) => files.locator('span').allTextContents()
const types = (items) => items.map((x) => x.split(';')[0])
export async function mixed(page, strip, picker, raster, original, files, input, writes) {
  check(
    'W16-005',
    [
      picker.isMultiple(),
      await picker.element().inputValue(),
      types(original),
      await names(files),
      await input.inputValue(),
      writes,
    ],
    [true, '', ['data:image/png', 'data:image/webp'], ['甲.txt', '乙.txt'], '保留正文', []],
  )
  const thumbs = page.locator('.composer .attachment-thumb')
  check(
    'W16-078',
    [
      await thumbs.count(),
      await thumbs.evaluateAll((nodes) =>
        nodes.map((el) => [el.getAttribute('aria-label'), el.querySelector('img')?.naturalWidth]),
      ),
    ],
    [
      2,
      [
        ['预览图片 1', 7],
        ['预览图片 2', 7],
      ],
    ],
  )
  check(
    'W16-079',
    await strip.locator('small').allTextContents(),
    raster.map((f) => f.mimeType.slice(6).toUpperCase() + ' · ' + Math.round(f.buffer.length / 1024) + ' KB'),
  )
}
export async function chooser(picker) {
  check(
    'W16-080',
    [picker.isMultiple(), await picker.element().getAttribute('accept')],
    [false, 'image/png,image/jpeg,image/webp'],
  )
}
export async function replace(page, original, newer, files, input) {
  check(
    'W16-017',
    [
      await page.getByText('图片仅支持 PNG、JPEG、WebP。').count(),
      await page.locator('.attachment-error').count(),
      types(newer)[0],
    ],
    [0, 0, 'data:image/jpeg'],
  )
  check(
    'W16-081',
    [
      types(newer),
      newer[0] !== original[0],
      newer[1] === original[1],
      await names(files),
      await input.inputValue(),
    ],
    [['data:image/jpeg', 'data:image/webp'], true, true, ['甲.txt', '乙.txt'], '保留正文'],
  )
}
export async function file(files, current, previous, writes) {
  check(
    'W16-085',
    [await names(files), current.length, current.every((v, i) => v === previous[i]), writes],
    [['乙.txt'], 2, true, []],
  )
}
export async function image(p, files, sources, original, writes) {
  check(
    'W16-082',
    [
      sources.length,
      sources[0] === original[1],
      await p.getByRole('button', { name: '预览图片 2', exact: true }).count(),
      await names(files),
      writes,
    ],
    [1, true, 0, ['乙.txt'], []],
  )
}
export async function retired(input, files, writes) {
  check('W16-007', [await input.inputValue(), await names(files), writes], ['选择后', [], []])
}
export async function busy(p, add, files, input) {
  const disabled = async (name) => p.getByRole('button', { name, exact: true }).isDisabled()
  check(
    'W16-009',
    [
      await add.isDisabled(),
      await disabled('更多附件选项'),
      await disabled('移除文件 先前.txt'),
      await disabled('替换'),
      await disabled('移除'),
      await disabled('预览图片 1'),
      await names(files),
      await input.inputValue(),
    ],
    [true, true, true, true, true, false, ['先前.txt'], '正在编辑'],
  )
}
export async function blocked(p, input, prevented, files, writes) {
  check(
    'W16-026',
    [
      prevented,
      await p.getByText('当前暂不能添加附件，请稍后重试。').isVisible(),
      await names(files),
      await input.inputValue(),
      writes,
    ],
    [true, true, ['先前.txt'], '正在编辑', []],
  )
}
export async function png(p, input, files, writes) {
  check(
    'W16-028',
    [await p.evaluate(() => window.chosen), await names(files), await input.inputValue(), writes],
    [['image/png'], ['保留.txt'], '草稿', []],
  )
}
export async function changed(page, mode, input) {
  const [id, note] =
    mode === 'draft'
      ? ['W16-035', '草稿已变化，请再次点击粘贴。']
      : ['W16-036', '当前暂不能添加附件，请稍后重试。']
  check(
    id,
    [
      await page.getByText(note).isVisible(),
      await input.inputValue(),
      await page.evaluate(() => window.calls),
    ],
    [true, '已改动', []],
  )
}
export function clipboard(info) {
  check('W16-024', [info.count, info.lengths[1]], [3, 3])
  check('W16-025', [info.lengths[0], info.lengths[2]], [0, 1])
  for (const [id, actual, mime] of [
    ['W16-029', info.order[0], 'image/jpeg'],
    ['W16-030', info.other[1], 'image/webp'],
    ['W16-031', info.order[1], 'image/gif'],
    ['W16-032', info.order[2], 'text/plain'],
    ['W16-033', info.other[0], 'application/custom'],
  ]) {
    check(id, actual, mime)
  }
}
export async function limit(page, panel, no, files, thumbs, writes) {
  const options = await panel.locator('li').allTextContents()
  check('W16-059', [await names(files), options[0], writes], [['一个.txt'], '两个.txt · 文本最多 1 个', []])
  check(
    'W16-077',
    [options, await thumbs.count(), await page.locator('.attachment-error').count(), writes],
    [['两个.txt · 文本最多 1 个', 'photo.jpeg · 图片最多 1 张'], 1, 0, []],
  )
  check(
    'W16-172',
    [await no.evaluate((el) => el === document.activeElement), await panel.isVisible(), writes],
    [true, true, []],
  )
}
export async function kept(page, thumbs, input, writes) {
  check(
    'W16-041',
    [
      await thumbs.count(),
      await page.locator('.composer .attachment-preview small').innerText(),
      await input.inputValue(),
      writes,
    ],
    [1, 'PNG · 0 KB', '保留文字', []],
  )
}
export async function over(page, panel, files, writes) {
  check(
    'W16-077',
    [
      await page.getByText('文件超过工程上传上限。').isVisible(),
      await panel.count(),
      await files.count(),
      writes,
    ],
    [true, 0, 0, []],
  )
}
export async function depart(page, panel, writes) {
  check(
    'W16-019',
    [
      await page.getByText('文件超过工程上传上限。').count(),
      await page.locator('.attachment-error').count(),
      await panel.count(),
      writes,
    ],
    [0, 0, 0, []],
  )
}
export function native(source, result) {
  const id = { 键盘: 'W16-022', 菜单: 'W16-023' }[source]
  check(id, result, [false, [['text/plain']], '原稿'])
}
