// Independent W23 expectations in row-major order. No app key tables are imported.
import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, input, probe, until } from './terminal_probe.mjs'

const legends = ['小写字母', '大写字母', '基础符号', '更多符号']
const ascii = [
  [
    113, 119, 101, 114, 116, 121, 117, 105, 111, 112, 97, 115, 100, 102, 103, 104, 106, 107, 108, 122, 120,
    99, 118, 98, 110, 109, 46,
  ],
  [
    81, 87, 69, 82, 84, 89, 85, 73, 79, 80, 65, 83, 68, 70, 71, 72, 74, 75, 76, 90, 88, 67, 86, 66, 78, 77,
    46,
  ],
  [
    49, 50, 51, 52, 53, 54, 55, 56, 57, 48, 35, 34, 58, 59, 40, 41, 36, 38, 64, 46, 44, 63, 33, 39, 124, 95,
    61,
  ],
  [
    91, 93, 123, 125, 60, 62, 94, 37, 43, 61, 95, 126, 92, 124, 58, 59, 96, 35, 36, 63, 33, 38, 42, 40, 41,
    44, 34,
  ],
]
const control = [
  17,
  23,
  5,
  18,
  20,
  25,
  21,
  9,
  15,
  16,
  1,
  19,
  4,
  6,
  7,
  8,
  10,
  11,
  12,
  26,
  24,
  3,
  null,
  2,
  14,
  13,
]
async function keyboard(ctx, s) {
  const { panel, page, activate } = ctx
  const key = (k) => button(panel, k)
  const tap = (k) => activate(key(k))
  const board = panel.locator('.terminal-keyboard.command')
  const chars = board.locator('.keys .line:not(.bottom) button:not(.special)')
  const layout = async (index, ctrl = false) =>
    board.evaluate(
      (el, { codes, ctrl, index }) => {
        const rows = [...el.querySelectorAll('.line:not(.bottom)')].map((row) =>
          [...row.querySelectorAll('button:not(.special)')].map((k) => k.textContent.trim().charCodeAt(0)),
        )
        const pressed = el.querySelector('.line .special[aria-pressed]')
        return (
          rows.map((r) => r.length).join() === '10,9,8' &&
          rows.flat().join() === codes.join() &&
          pressed?.getAttribute('aria-pressed') === String(index === 1 || index === 3) &&
          pressed?.getAttribute('aria-label') === (index < 2 ? '大写' : '更多符号') &&
          el.querySelector('.aux [aria-pressed]')?.getAttribute('aria-pressed') === String(ctrl) &&
          !document.activeElement?.matches('.native-input')
        )
      },
      { codes: ascii[index], ctrl, index },
    )
  await tap('命令键盘')
  await tap('大写')
  check('W23-455', (await layout(1)) && !s.frames, '字母页明确切换一次性大写，第三行切换键标为按下')
  await tap('大写')
  check('W23-456', (await layout(0)) && !s.frames, '再次点击关闭一次性大写，恢复小写排列')
  await tap('大写')
  await tap('123')
  check('W23-457', (await layout(2)) && !s.frames, '从大写页切到基础符号页，清除一次性大写')
  await tap('更多符号')
  check('W23-459', (await layout(3)) && !s.frames, '切换第二组符号，按下状态与三行排列一致')
  await tap('更多符号')
  check('W23-460', (await layout(2)) && !s.frames, '再次点击回到基础符号页，按下态复位')
  await tap('ABC')
  const basic = await layout(0)
  await tap('123')
  await tap('更多符号')
  await tap('ABC')
  check(
    'W23-458',
    basic && (await layout(0)) && !s.frames,
    '从两组符号页分别点击 ABC 后都重置为小写，未发送终端字节',
  )
  async function individual(id, index, pos, code, isCtrl) {
    if (index === 1) await tap('大写')
    if (isCtrl) await tap('Ctrl')
    assert.ok(await layout(index, isCtrl))
    const location = pos < 10 ? [1, pos + 1] : pos < 19 ? [2, pos - 9] : [3, pos - 18]
    const element = chars.nth(pos)
    const description = legends[index] + '页，第' + location[0] + '行第' + location[1] + '键'
    const after = index === 1 ? 0 : index
    if (code === null) {
      const n = s.frames
      const before = await page.evaluate(() => window.fixtureState.reads)
      await activate(element)
      const dialog = panel.getByRole('dialog', { name: '确认粘贴', exact: true })
      await dialog.waitFor()
      const projected = await dialog.locator('pre').evaluate((el) => el.textContent === '☆\n☆')
      await activate(button(dialog, '取消'))
      await dialog.waitFor({ state: 'detached' })
      check(
        'W23-' + id,
        projected &&
          (await page.evaluate((n) => window.fixtureState.reads === n + 1, before)) &&
          (await layout(after)) &&
          s.frames === n &&
          (await confirmed(ctx)),
        description + ' 的 Ctrl 组合走模拟剪贴板，预览取消后无控制码、回车或粘贴，修饰已复位',
      )
      return
    }
    const single = await input(ctx, s, Buffer.from([code]), () => activate(element))
    await until(() => confirmed(ctx))
    const ok = single && (await layout(after)) && ctx.streams.length === 1 && !s.closed
    check(
      'W23-' + id,
      ok,
      description +
        (isCtrl ? ' 的 Ctrl 组合' : '') +
        ' 发送定义中的单个字节，已核对原通道、接收计数、修饰复位、后续布局与输入焦点',
    )
    if (id === 491) check('W23-461', ok && after === 0, '首个大写普通字母写入一次，立即切回小写页')
    if (id === 545) check('W23-463', ok && after === 3, '首个扩展符号写入一次，保留扩展页和切换键按下态')
  }
  for (let index = 0; index < 4; index++) {
    if (index === 2) await tap('123')
    if (index === 3) await tap('更多符号')
    for (const [pos, code] of ascii[index].entries())
      await individual(464 + 27 * index + pos, index, pos, code, false)
  }
  await tap('ABC')
  await page.evaluate(() => {
    navigator.clipboard.readText = async () => {
      window.fixtureState.reads++
      return '☆\n☆'
    }
  })
  for (let index = 0; index < 2; index++)
    for (const [pos, code] of control.entries())
      await individual(572 + 26 * index + pos, index, pos, code, true)
  await tap('Ctrl')
  const space = await input(ctx, s, ' ', () => tap('空格'))
  await until(() => confirmed(ctx))
  check('W23-454', space && (await layout(0)), 'Ctrl 加空格发送普通空格并复位，保持命令模式')
  await tap('123')
  await individual(624, 2, 18, 0, true)
  await individual(625, 2, 25, 31, true)
  await tap('更多符号')
  for (const [id, pos, code] of [
    [626, 0, 27],
    [627, 1, 29],
    [628, 6, 30],
    [629, 10, 31],
    [630, 12, 28],
  ])
    await individual(id, 3, pos, code, true)
  await tap('Ctrl')
  const plus = await input(ctx, s, '+', () => tap('+'))
  await until(() => confirmed(ctx))
  check('W23-453', plus && (await layout(3)), 'Ctrl 加加号原样送出普通字符，修饰复位且保留扩展符号页')
  assert.ok(
    s.frames === 167 &&
      s.bytes === 167 &&
      (await page.evaluate(() => window.fixtureState.reads === 2 && !window.fixtureState.writes)),
  )
}
await probe(async (ctx) => {
  if (!ctx.enabled) return
  assert.ok(narrow, 'Use --simulation --narrow')
  await keyboard(ctx, await attach(ctx))
})
