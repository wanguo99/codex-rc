import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, input, manage, probe, until } from './terminal_probe.mjs'

const codes = {
  'Ctrl+C': '\x03',
  Esc: '\x1b',
  Tab: '\t',
  '↑': '\x1b[A',
  '↓': '\x1b[B',
  '←': '\x1b[D',
  '→': '\x1b[C',
  Home: '\x1b[H',
  End: '\x1b[F',
  回车: '\r',
  退格: '\x7f',
  空格: ' ',
}
async function run(ctx) {
  if (!ctx.enabled) return
  assert.ok(narrow, 'Use --simulation --narrow')
  const { page, panel, activate } = ctx
  const stream = await attach(ctx)
  const field = panel.locator('.native-input')
  const keyboard = panel.locator('.terminal-keyboard')
  const key = (name) => button(keyboard, name)
  const tap = (name) => activate(key(name))
  const pressed = async (k) => (await key(k).getAttribute('aria-pressed')) === 'true'
  const expanded = async () => (await key('更多按键').getAttribute('aria-expanded')) === 'true'
  const active = () => field.evaluate((e) => e === document.activeElement)
  async function mode(m) {
    return (
      (await panel.locator('.terminal-keyboard.' + m).isVisible()) &&
      (await active()) === (m === 'system') &&
      (await field.inputValue()) === ''
    )
  }
  async function read() {
    const rows = keyboard.locator('.aux')
    return (
      (await mode('read')) &&
      (await rows.count()) === 1 &&
      (await rows.locator('button').allTextContents()).join() === 'Esc,Tab,↑,↓,回车,命令键盘,系统键盘'
    )
  }
  async function cleanCommand() {
    return (
      (await mode('command')) &&
      !(await expanded()) &&
      !(await pressed('Ctrl')) &&
      (await key('k').isVisible()) &&
      !(await pressed('大写'))
    )
  }
  async function sent(k, v = codes[k] ?? k, action = () => tap(k)) {
    const ok = await input(ctx, stream, v, action)
    await until(() => confirmed(ctx))
    return ok && !stream.closed && ctx.streams.length === 1
  }
  async function collapse(m) {
    const system = m === 'system'
    const start = system ? 414 : 418
    const fill = () => (system ? field.fill('k') : tap('k'))
    const rows = keyboard.locator('.aux')
    const main = (await rows.locator('button').allTextContents()).join()
    await tap('更多按键')
    const labels = system ? 'Ctrl+C,Alt,←,→,Home,End' : 'Ctrl+C,Alt,Home,End'
    check(
      'W23-' + start,
      (await mode(m)) &&
        (await expanded()) &&
        (await rows.count()) === 2 &&
        (await rows.first().locator('button').allTextContents()).join() === labels,
      m + ' 展开附加行，仅在主行上方显示 ' + labels,
    )
    await tap('更多按键')
    check(
      'W23-' + (start + 1),
      (await mode(m)) &&
        !(await expanded()) &&
        (await rows.count()) === 1 &&
        (await rows.locator('button').allTextContents()).join() === main,
      m + ' 收回附加行，主行及原输入模式保留',
    )
    for (const [k, delta, expected] of [
      ['Alt', 2, 'k'],
      ['Ctrl', 3, '\x0b'],
    ]) {
      await tap('更多按键')
      await tap(k)
      assert.ok(await pressed(k))
      await tap('更多按键')
      const armed = await pressed('Ctrl')
      check(
        'W23-' + (start + delta),
        armed === (k === 'Ctrl') &&
          !(await expanded()) &&
          (await sent('k', expected, fill)) &&
          !(await pressed('Ctrl')) &&
          (await mode(m)),
        m +
          ' 选中 ' +
          k +
          ' 后收回，' +
          (k === 'Ctrl' ? '可见修饰保持，下一字符仅发控制码' : '隐藏修饰取消，下一字符无前缀'),
      )
    }
    await tap('更多按键')
  }
  check('W23-191', await read(), '触摸窄屏阅读行只含七项快捷操作，原生输入框未聚焦')
  for (const [i, k] of ['Esc', 'Tab', '↑', '↓', '回车'].entries()) {
    check(
      'W23-' + (422 + i),
      (await sent(k)) && (await read()),
      '阅读模式点 ' + k + '，只发单个匹配序列并保持阅读',
    )
  }
  await manage(ctx, true)
  const management = button(panel, '终端 1 管理')
  assert.equal(await management.getAttribute('aria-expanded'), 'true')
  await tap('命令键盘')
  check(
    'W23-410',
    (await cleanCommand()) &&
      (await management.getAttribute('aria-expanded')) === 'false' &&
      (await panel.locator('.screen').isVisible()),
    '从阅读模式切入小写命令页，管理区关闭且屏幕保持可见',
  )
  await tap('123')
  await tap('更多符号')
  await tap('更多按键')
  await tap('Ctrl')
  await tap('系统键盘')
  check(
    'W23-412',
    (await mode('system')) &&
      !(await expanded()) &&
      !(await pressed('Ctrl')) &&
      (await keyboard.locator('.keys').count()) === 0,
    '切入系统模式后输入框聚焦，命令布局、修饰和附加行消失',
  )
  await collapse('system')
  for (const [i, k] of ['Ctrl+C', 'Esc', '↑', 'Tab', '←', '↓', '→', 'Home', 'End'].entries()) {
    if (i > 6) await tap('Ctrl')
    check(
      'W23-' + (i > 6 ? 420 + i : 177 + i),
      (await sent(k)) && (await mode('system')) && !(await pressed('Ctrl')),
      '系统模式点 ' + k + ' 只发预期序列，原生焦点保留，修饰已清空',
    )
  }
  await tap('Ctrl')
  await field.evaluate((el) => {
    el.value = 'k'
  })
  await tap('命令键盘')
  check('W23-411', await cleanCommand(), '切回命令模式移除原生焦点、暂存值、附加行和 Ctrl，未转发暂存值')
  await tap('大写')
  await tap('更多按键')
  await tap('Alt')
  await tap('收起键盘')
  const folded = await read()
  await tap('命令键盘')
  check('W23-413', folded && (await cleanCommand()), '收起后恢复阅读单行，再打开仅小写字母且未保留上一布局')
  await collapse('command')
  for (const [i, k] of [
    'Esc',
    'Tab',
    '←',
    '↑',
    '↓',
    '→',
    'Ctrl+C',
    'Home',
    'End',
    '退格',
    '/',
    '-',
    '空格',
    '回车',
  ].entries()) {
    const id = 429 + i,
      consumes = id >= 439 && id <= 441,
      retains = (id >= 431 && id <= 434) || id === 438
    const shift = consumes || retains
    if (shift) await tap('大写')
    if (id === 435 || id === 442) await tap('Alt')
    assert.equal(await pressed('Alt'), id === 435 || id === 442)
    const ok =
      (await sent(k)) &&
      (await mode('command')) &&
      (await pressed('大写')) === retains &&
      !(await pressed('Alt'))
    check(
      'W23-' + id,
      ok,
      '命令模式点 ' +
        k +
        ' 仅发匹配序列，' +
        (retains ? '一次大写保留' : consumes ? '大写已消耗' : '布局保留且无待用修饰'),
    )
    if (id === 435 || id === 442)
      check('W23-' + (id === 435 ? 451 : 452), ok, '预选 Alt 后点 ' + k + '，无多余前缀且 Alt 复位')
    if (retains) {
      const upper = (await sent('K')) && !(await pressed('大写'))
      assert.ok(upper)
      if (id === 438) check('W23-462', upper, '四向键和退格分别不消耗一次大写，随后大写字母消费修饰')
    }
  }
  for (const [k, other, id, code] of [
    ['Ctrl', 'Alt', 443, '\x0b'],
    ['Alt', 'Ctrl', 446, '\x1bk'],
  ]) {
    const n = stream.frames
    await tap(k)
    check(
      'W23-' + id,
      (await pressed(k)) && stream.frames === n && (await sent('k', code)) && !(await pressed(k)),
      k + ' 显示按下，作用于单个小写字母后复位',
    )
    await tap(k)
    await tap(k)
    check(
      'W23-' + (id + 1),
      !(await pressed(k)) && stream.frames === n + 1 && (await sent('k')),
      k + ' 连点取消，不写入，下次仅发普通键',
    )
    await tap(other)
    await tap(k)
    check(
      'W23-' + (id + 2),
      (await pressed(k)) &&
        !(await pressed(other)) &&
        (await sent('k', code)) &&
        !(await pressed(k)) &&
        !(await pressed(other)),
      other + ' 后点 ' + k + '，仅最后一次选择生效，随后复位',
    )
  }
  await tap('Alt')
  check(
    'W23-449',
    (await sent('k', '\x1bk')) && !(await pressed('Alt')) && (await sent('k')),
    '连续两次普通键中仅首次附加 Esc 前缀',
  )
  await tap('Alt')
  check(
    'W23-450',
    (await sent('Esc', '\x1b\x1b')) && !(await pressed('Alt')) && (await mode('command')),
    'Alt 后点 Esc 发送两个连续 0x1B 并复位',
  )
  for (const [id, k] of [
    [189, 'Ctrl'],
    [190, 'Alt'],
  ]) {
    await tap(k)
    assert.ok(await pressed(k))
    if (id === 189) await page.evaluate(() => window.dispatchEvent(new Event('blur')))
    else await panel.evaluate((el) => el.dispatchEvent(new FocusEvent('focusout', { bubbles: true })))
    check(
      'W23-' + id,
      !(await pressed(k)) && (await sent('k')),
      '合成' + (id === 189 ? '窗口失焦' : '面板焦点移出') + '，' + k + ' 未延用到下一字符',
    )
  }
  await tap('系统键盘')
  await page.evaluate(() => {
    navigator.clipboard.readText = () =>
      new Promise((r) => {
        window.finishRead = () => r('k')
      })
  })
  await activate(button(panel, '粘贴'))
  await page.waitForFunction(() => !!window.finishRead)
  await tap('Ctrl')
  await field.evaluate((el) => {
    el.value = 'k'
  })
  const flushed = await sent('回车', ['k', '\r'])
  await page.evaluate(() => window.finishRead())
  await page.waitForTimeout(90)
  check(
    'W23-184',
    flushed && (await read()) && (await confirmed(ctx)) && !ctx.invalid,
    '系统回车清除修饰，暂存与回车依次各一帧，返回阅读，迟到剪贴板被丢弃',
  )
}
await probe(run)
